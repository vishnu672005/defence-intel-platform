"""Collect military expenditure from the World Bank API and build the analytics table.
Outputs: data/raw/milex_worldbank_<date>.csv and data/processed/milex_clean.parquet
"""
import os, requests
import pandas as pd
from datetime import datetime, timezone

os.makedirs("data/raw", exist_ok=True)
os.makedirs("data/processed", exist_ok=True)

COUNTRIES = ["IND", "CHN", "PAK", "USA", "RUS", "GBR", "FRA", "DEU", "JPN", "ISR", "SAU", "KOR", "AUS"]
INDICATORS = {
    "MS.MIL.XPND.CD":    "milex_usd",           # current USD
    "MS.MIL.XPND.GD.ZS": "milex_pct_gdp",       # % of GDP
    "MS.MIL.XPND.ZS":    "milex_pct_govt_exp",  # % of government expenditure
}


def fetch_indicator(code, countries, start=1990, end=2025):
    url = f"https://api.worldbank.org/v2/country/{';'.join(countries)}/indicator/{code}"
    r = requests.get(url, params={"format": "json", "per_page": 5000, "date": f"{start}:{end}"}, timeout=30)
    r.raise_for_status()
    payload = r.json()
    if len(payload) < 2 or payload[1] is None:
        return pd.DataFrame()
    return pd.DataFrame([{"country_code": d["countryiso3code"], "country": d["country"]["value"],
                          "year": int(d["date"]), "value": d["value"]} for d in payload[1]])


now = datetime.now(timezone.utc)
frames = []
for code, name in INDICATORS.items():
    df = fetch_indicator(code, COUNTRIES).rename(columns={"value": name})
    frames.append(df.set_index(["country_code", "country", "year"])[[name]])
milex = pd.concat(frames, axis=1).reset_index()
milex["ingested_at"] = now.isoformat()
milex.to_csv(f"data/raw/milex_worldbank_{now:%Y%m%d}.csv", index=False)

df = milex.sort_values(["country_code", "year"]).reset_index(drop=True)
df["milex_yoy_pct"] = df.groupby("country_code").milex_usd.pct_change(fill_method=None) * 100
prev5 = df.groupby("country_code").milex_usd.shift(5)
df["milex_cagr_5y_pct"] = ((df.milex_usd / prev5) ** (1 / 5) - 1) * 100
df["rank_in_year"] = df.groupby("year").milex_usd.rank(ascending=False, method="min")
df["share_of_group_pct"] = df.milex_usd / df.groupby("year").milex_usd.transform("sum") * 100
india = df[df.country_code == "IND"].set_index("year").milex_usd
df["india_to_country_ratio"] = df.year.map(india) / df.milex_usd
df["is_missing_usd"] = df.milex_usd.isna()
for c in ["milex_yoy_pct", "milex_cagr_5y_pct", "share_of_group_pct", "india_to_country_ratio"]:
    df[c] = df[c].round(3)
df.to_parquet("data/processed/milex_clean.parquet", index=False)

print(df.shape)
print(df[df.year == 2025][["country_code", "milex_usd", "rank_in_year", "share_of_group_pct"]]
      .sort_values("rank_in_year").to_string(index=False))
