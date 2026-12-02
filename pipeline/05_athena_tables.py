"""Create the Athena database and external tables over the Parquet files in S3.
Column definitions are read from each Parquet file, so types always match.
Usage: BUCKET=your-bucket AWS_REGION=ap-southeast-2 python pipeline/05_athena_tables.py
"""
import os, time, boto3
import pyarrow.parquet as pq

BUCKET = os.environ["BUCKET"]
DB = "defence_intel"
athena = boto3.client("athena", region_name=os.getenv("AWS_REGION", "ap-southeast-2"))
OUT = f"s3://{BUCKET}/athena-results/"


def run(sql, db=None):
    kw = {"QueryString": sql, "ResultConfiguration": {"OutputLocation": OUT}}
    if db:
        kw["QueryExecutionContext"] = {"Database": db}
    qid = athena.start_query_execution(**kw)["QueryExecutionId"]
    while True:
        st = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if st["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if st["State"] != "SUCCEEDED":
        raise RuntimeError(f"{st['State']}: {st.get('StateChangeReason')}\n{sql[:300]}")
    return qid


def athena_type(t):
    t = str(t)
    if t.startswith("int64"): return "bigint"
    if t.startswith("int32"): return "int"
    if t in ("double", "float64"): return "double"
    if t == "float": return "float"
    if t == "bool": return "boolean"
    return "string"


run(f"CREATE DATABASE IF NOT EXISTS {DB}")
tables = {
    "milex":               ("data/processed/milex_clean.parquet",            "processed/milex/"),
    "arms_imports_yearly": ("data/processed/sipri_imports_yearly.parquet",   "processed/arms_imports_yearly/"),
    "india_deliveries":    ("data/processed/sipri_india_deliveries.parquet", "processed/india_deliveries/"),
    "india_orders":        ("data/processed/sipri_india_orders.parquet",     "processed/india_orders/"),
    "geo_events":          ("data/processed/geo_events.parquet",             "processed/geo_events/"),
}
for name, (local, prefix) in tables.items():
    schema = pq.read_schema(local)
    cols = ",\n  ".join(f"`{f.name}` {athena_type(f.type)}" for f in schema)
    run(f"DROP TABLE IF EXISTS {DB}.{name}")
    run(f"CREATE EXTERNAL TABLE {DB}.{name} (\n  {cols}\n) STORED AS PARQUET\nLOCATION 's3://{BUCKET}/{prefix}'")
    print("created", name, "-", len(schema), "columns")
