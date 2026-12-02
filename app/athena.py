import os, time
import boto3
import pandas as pd

REGION = os.getenv("AWS_REGION", "ap-southeast-2")
DB = os.getenv("ATHENA_DB", "defence_intel")
OUTPUT = os.getenv("ATHENA_OUTPUT")          # s3://<bucket>/athena-results/
TTL = int(os.getenv("CACHE_TTL", "300"))     # seconds

_client = None
_cache = {}


def _athena():
    global _client
    if _client is None:
        _client = boto3.client("athena", region_name=REGION)
    return _client


def _convert(df):
    for col in df.columns:
        s = df[col]
        nn = s.dropna()
        if len(nn) and nn.isin(["true", "false"]).all():
            df[col] = s.map({"true": True, "false": False})
            continue
        num = pd.to_numeric(s, errors="coerce")
        if num.notna().sum() == s.notna().sum():
            df[col] = num
    return df


def query(sql: str) -> pd.DataFrame:
    """Run SQL on Athena and return a DataFrame. Results are cached for TTL seconds."""
    hit = _cache.get(sql)
    if hit and time.time() - hit[0] < TTL:
        return hit[1].copy()
    c = _athena()
    qid = c.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": DB},
        ResultConfiguration={"OutputLocation": OUTPUT},
    )["QueryExecutionId"]
    for _ in range(120):
        st = c.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if st["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(0.5)
    if st["State"] != "SUCCEEDED":
        raise RuntimeError(f"Athena {st['State']}: {st.get('StateChangeReason')}")
    rows = []
    for page in c.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        rows += [[x.get("VarCharValue") for x in r["Data"]] for r in page["ResultSet"]["Rows"]]
    df = _convert(pd.DataFrame(rows[1:], columns=rows[0]))
    _cache[sql] = (time.time(), df)
    return df.copy()


def records(df: pd.DataFrame):
    """DataFrame -> JSON-safe list of dicts (NaN becomes null)."""
    return df.astype(object).where(pd.notna(df), None).to_dict("records")
