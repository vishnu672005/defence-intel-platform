"""Daily refresh of military-expenditure data (World Bank API -> S3 raw + processed zones).

Runtime: Python 3.12 with the AWSSDKPandas-Python312 layer (pandas + pyarrow).
Environment variable: BUCKET
Trigger: EventBridge Scheduler, cron(0 6 * * ? *) in Asia/Kolkata.
"""
import os, io, json, urllib.request, urllib.parse
from datetime import datetime, timezone
import boto3
import pandas as pd

BUCKET = os.environ["BUCKET"]
s3 = boto3.client("s3")

COUNTRIES = ["IND", "CHN", "PAK", "USA", "RUS", "GBR", "FRA", "DEU", "JPN", "ISR", "SAU", "KOR", "AUS"]
INDICATORS = {
    "MS.MIL.XPND.CD":    "milex_usd",
    "MS.MIL.XPND.GD.ZS": "milex_pct_gdp",
    "MS.MIL.XPND.ZS":    "milex_pct_govt_exp",
}


def fetch_indicator(code, end_year):
    url = (f"https://api.worldbank.org/v2/country/{';'.join(COUNTRIES)}/indicator/{code}?"
           + urllib.parse.urlencode({"format": "json", "per_page": 5000, "date": f"1990:{end_year}"}))
    with urllib.request.urlopen(url, timeout=30) as r:
        payload = json.load(r)
    if len(payload) < 2 or payload[1] is None:
        return pd.DataFrame(columns=["country_code", "country", "year", "value"])
    return pd.DataFrame([{
        "country_code": d["countryiso3code"],
        "country": d["country"]["value"],
        "year": int(d["date"]),
        "value": d["value"],
    } for d in payload[1]])


def lambda_handler(event, context):
    now = datetime.now(timezone.utc)

    # 1. Collect
    frames = []
    for code, name in INDICATORS.items():
        df = fetch_indicator(code, now.year).rename(columns={"value": name})
        frames.append(df.set_index(["country_code", "country", "year"])[[name]])
    milex = pd.concat(frames, axis=1).reset_index()
    last_year = int(milex.dropna(subset=["milex_usd"]).year.max())
    milex = milex[milex.year <= last_year].copy()
    milex["ingested_at"] = now.isoformat()

    # 2. Raw zone: untouched snapshot in a dated folder
    raw_key = f"raw/worldbank_milex/ingest_date={now:%Y-%m-%d}/milex_worldbank_{now:%Y%m%d}.csv"
    s3.put_object(Bucket=BUCKET, Key=raw_key, Body=milex.to_csv(index=False).encode("utf-8"))

    # 3. Process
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

    # 4. Processed zone: Parquet that Athena reads
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    s3.put_object(Bucket=BUCKET, Key="processed/milex/milex_clean.parquet", Body=buf.getvalue())

    result = {"rows": len(df), "latest_year": last_year, "raw_key": raw_key}
    print(result)
    return result
