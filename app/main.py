import re
from typing import Optional
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query
from app import athena

app = FastAPI(title="Defence Intelligence API", version="0.1")
ISO3 = re.compile(r"^[A-Z]{3}$")

DECADE_SQL = """
SELECT decade, supplier_group, ROUND(tiv, 1) AS tiv_millions,
       ROUND(100.0 * tiv / SUM(tiv) OVER (PARTITION BY decade), 1) AS share_pct
FROM (
    SELECT CAST(FLOOR(year / 10) * 10 AS INTEGER) AS decade, supplier_group, SUM(tiv_millions) AS tiv
    FROM india_deliveries GROUP BY 1, 2
)
ORDER BY decade, tiv DESC
"""


def parse_countries(raw: str):
    codes = [c.strip().upper() for c in raw.split(",") if c.strip()]
    if not codes or len(codes) > 13 or not all(ISO3.match(c) for c in codes):
        raise HTTPException(400, "countries must be 1-13 comma-separated ISO3 codes, e.g. IND,CHN,PAK")
    return codes


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/expenditure/compare")
def expenditure_compare(countries: str = "IND,CHN,PAK",
                        start: int = Query(2000, ge=1990, le=2025),
                        end: int = Query(2025, ge=1990, le=2025)):
    codes = ", ".join(f"'{c}'" for c in parse_countries(countries))
    df = athena.query(f"""
        SELECT country_code, country, year, milex_usd, milex_pct_gdp, rank_in_year, share_of_group_pct
        FROM milex WHERE country_code IN ({codes}) AND year BETWEEN {start} AND {end}
        ORDER BY year, country_code""")
    return athena.records(df)


@app.get("/expenditure/latest")
def expenditure_latest():
    df = athena.query("""
        SELECT country_code, country, year, milex_usd, milex_pct_gdp, rank_in_year,
               share_of_group_pct, milex_cagr_5y_pct, india_to_country_ratio
        FROM milex
        WHERE year = (SELECT MAX(year) FROM milex WHERE milex_usd IS NOT NULL)
        ORDER BY rank_in_year""")
    return athena.records(df)


@app.get("/arms/imports/yearly")
def arms_imports_yearly():
    df = athena.query("""
        SELECT i.year, i.tiv_millions AS india_tiv, w.tiv_millions AS world_tiv,
               ROUND(100.0 * i.tiv_millions / w.tiv_millions, 2) AS india_share_pct
        FROM arms_imports_yearly i JOIN arms_imports_yearly w ON i.year = w.year
        WHERE i.country = 'India' AND w.country = 'Total world import'
        ORDER BY i.year""")
    return athena.records(df)


@app.get("/arms/suppliers")
def arms_suppliers(decade: Optional[int] = Query(None, ge=1990, le=2020)):
    df = athena.query(DECADE_SQL)
    if decade is not None:
        df = df[df.decade == decade]
    return athena.records(df)


@app.get("/arms/weapons")
def arms_weapons(top: int = Query(10, ge=1, le=30)):
    df = athena.query(f"""
        SELECT weapon_type, ROUND(SUM(tiv_millions), 0) AS tiv_millions,
               COUNT(DISTINCT designation) AS systems
        FROM india_deliveries GROUP BY 1 ORDER BY 2 DESC LIMIT {top}""")
    return athena.records(df)


@app.get("/arms/orders/yearly")
def arms_orders_yearly():
    df = athena.query("""
        SELECT order_year, COUNT(*) AS deals, ROUND(SUM(tiv_order), 0) AS ordered_tiv
        FROM india_orders GROUP BY 1 ORDER BY 1""")
    return athena.records(df)


@app.get("/events")
def events(armed_only: bool = True, limit: int = Query(500, ge=1, le=1000)):
    cond = "is_armed_incident" if armed_only else "map_quality = 'high'"
    df = athena.query(f"""
        SELECT date, event_type, actor1_name, actor2_name, location, location_country,
               lat, lon, num_mentions, source_url
        FROM geo_events WHERE {cond} ORDER BY num_mentions DESC LIMIT {limit}""")
    return athena.records(df)


@app.get("/report/india")
def report_india():
    lines = []
    latest = athena.query("""
        SELECT year, milex_usd, rank_in_year, share_of_group_pct, milex_cagr_5y_pct
        FROM milex WHERE country_code = 'IND' AND milex_usd IS NOT NULL
        ORDER BY year DESC LIMIT 1""")
    r = latest.iloc[0]
    y = int(r.year)
    peers = athena.query(f"""SELECT country_code, milex_usd FROM milex
        WHERE year = {y} AND country_code IN ('CHN', 'PAK')""").set_index("country_code").milex_usd
    lines.append(f"In {y}, India's military expenditure was ${r.milex_usd/1e9:.1f}B, ranking "
                 f"{int(r.rank_in_year)} of the 13 countries tracked and {r.share_of_group_pct:.1f}% of their combined total.")
    if "CHN" in peers and "PAK" in peers:
        lines.append(f"China spent {peers['CHN']/r.milex_usd:.1f}x India's level, while India spent "
                     f"{r.milex_usd/peers['PAK']:.1f}x Pakistan's.")
    if r.milex_cagr_5y_pct == r.milex_cagr_5y_pct:
        lines.append(f"India's spending grew at {r.milex_cagr_5y_pct:.1f}% a year over the last five years (current USD).")

    sup = athena.query(DECADE_SQL)
    rus = sup[sup.supplier_group == "Russia/USSR"].sort_values("decade")
    last_dec = int(sup.decade.max())
    if len(rus) >= 2:
        a, b = rus.iloc[0], rus.iloc[-1]
        lines.append(f"Russia/USSR supplied {a.share_pct:.1f}% of India's arms imports in the {int(a.decade)}s "
                     f"and {b.share_pct:.1f}% in the {int(b.decade)}s (to 2025).")
    others = sup[(sup.decade == last_dec) & (sup.supplier_group != "Russia/USSR")].sort_values("share_pct", ascending=False)
    if len(others):
        o = others.iloc[0]
        lines.append(f"The largest other supplier in the {last_dec}s is {o.supplier_group} at {o.share_pct:.1f}%.")

    imp = athena.query("""
        SELECT i.year, ROUND(100.0 * i.tiv_millions / w.tiv_millions, 1) AS share
        FROM arms_imports_yearly i JOIN arms_imports_yearly w ON i.year = w.year
        WHERE i.country = 'India' AND w.country = 'Total world import' ORDER BY i.year""")
    pk = imp.loc[imp.share.idxmax()]
    lines.append(f"India's share of world arms imports peaked at {pk.share:.1f}% in {int(pk.year)} "
                 f"and was {imp.iloc[-1].share:.1f}% in {int(imp.iloc[-1].year)}.")

    ev = athena.query("SELECT COUNT(*) AS n, MIN(date) AS d0, MAX(date) AS d1 FROM geo_events WHERE is_armed_incident").iloc[0]
    lines.append(f"{int(ev.n)} armed incidents were reported in India, Pakistan and China between {ev.d0} and {ev.d1} "
                 f"(automated GDELT coding, so some events may be misclassified).")

    return {"as_of_year": y, "generated_at": datetime.now(timezone.utc).isoformat(), "summary": lines}
