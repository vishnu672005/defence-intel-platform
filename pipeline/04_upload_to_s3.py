"""Upload raw files (dated folders) and processed Parquet tables (one folder per table).
Usage: BUCKET=your-bucket AWS_REGION=ap-southeast-2 python pipeline/04_upload_to_s3.py
"""
import os, glob, boto3
from datetime import datetime, timezone

BUCKET = os.environ["BUCKET"]
s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION", "ap-southeast-2"))
today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

raw_map = {
    "data/raw/milex_worldbank_*.csv":      "raw/worldbank_milex",
    "data/sipri_arms_transfers.csv":       "raw/sipri_imports",
    "data/sipri_trade_register_india.csv": "raw/sipri_trade_register",
}
for pattern, prefix in raw_map.items():
    for path in glob.glob(pattern):
        key = f"{prefix}/ingest_date={today}/{os.path.basename(path)}"
        s3.upload_file(path, BUCKET, key)
        print("uploaded", key)

processed_map = {
    "data/processed/milex_clean.parquet":            "processed/milex/milex_clean.parquet",
    "data/processed/sipri_imports_yearly.parquet":   "processed/arms_imports_yearly/sipri_imports_yearly.parquet",
    "data/processed/sipri_india_deliveries.parquet": "processed/india_deliveries/sipri_india_deliveries.parquet",
    "data/processed/sipri_india_orders.parquet":     "processed/india_orders/sipri_india_orders.parquet",
    "data/processed/geo_events.parquet":             "processed/geo_events/geo_events.parquet",
}
for path, key in processed_map.items():
    if os.path.exists(path):
        s3.upload_file(path, BUCKET, key)
        print("uploaded", key)
    else:
        print("MISSING locally:", path)
