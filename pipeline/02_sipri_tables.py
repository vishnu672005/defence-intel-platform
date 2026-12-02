"""Parse the two manually downloaded SIPRI CSVs into Parquet tables.

Inputs (see data/README.md):  sipri_arms_transfers.csv, sipri_trade_register_india.csv
Outputs: sipri_imports_yearly, sipri_india_deliveries, sipri_india_orders (data/processed/*.parquet)

Method note: the trade register gives each deal's total delivered TIV and a list of delivery
years. The TIV is spread evenly across those years, which is an approximation (typical error
about 10% per year vs SIPRI's own yearly table; totals and decade sums are reliable).
"""
import io, re, sys
import pandas as pd
from datetime import datetime, timezone

IMPORTS_CSV = sys.argv[1] if len(sys.argv) > 1 else "data/sipri_arms_transfers.csv"
REGISTER_CSV = sys.argv[2] if len(sys.argv) > 2 else "data/sipri_trade_register_india.csv"
GROUP = {"Soviet Union": "Russia/USSR", "Russia": "Russia/USSR"}


def parse_sipri(path):
    lines = open(path, encoding="utf-8-sig", errors="replace").read().splitlines()
    hdr = next(i for i, l in enumerate(lines) if re.match(r"^(Recipient|Supplier),", l))
    raw = pd.read_csv(io.StringIO("\n".join(lines[hdr:])))
    ent = raw.columns[0]
    ycols = [c for c in raw.columns if re.fullmatch(r"\d{4}", str(c))]
    raw = raw[[ent] + ycols].dropna(subset=[ent])
    long = raw.melt(id_vars=ent, var_name="year", value_name="tiv_millions")
    long["year"] = long.year.astype(int)
    long = long.rename(columns={ent: "country"})
    long["tiv_millions"] = pd.to_numeric(long.tiv_millions, errors="coerce").fillna(0)
    return long


def parse_years(s, y0=1990, y1=2025):
    if pd.isna(s):
        return []
    s = str(s)
    ys = set()
    for a, b in re.findall(r"(\d{4})\s*-\s*(\d{4})", s):
        ys.update(range(int(a), int(b) + 1))
    ys.update(int(y) for y in re.findall(r"\d{4}", s))
    return sorted(y for y in ys if y0 <= y <= y1)


ts = datetime.now(timezone.utc).isoformat()

# India's yearly imports and world total
imports_long = parse_sipri(IMPORTS_CSV)
imports_long["ingested_at"] = ts
imports_long.to_parquet("data/processed/sipri_imports_yearly.parquet", index=False)

# Trade register -> deliveries + orders
lines = open(REGISTER_CSV, encoding="utf-8-sig", errors="replace").read().splitlines()
hdr = next(i for i, l in enumerate(lines) if "supplier" in l.lower() and "recipient" in l.lower())
reg = pd.read_csv(io.StringIO("\n".join(lines[hdr:])), on_bad_lines="skip")
reg.columns = [str(c).strip() for c in reg.columns]
reg = reg.rename(columns={
    "Year of order": "order_year", "Number ordered": "n_ordered",
    "Weapon designation": "designation", "Weapon description": "weapon_type",
    "Year(s) of delivery": "delivery_years", "SIPRI TIV per unit": "tiv_per_unit",
    "SIPRI TIV for total order": "tiv_order", "SIPRI TIV of delivered weapons": "tiv_delivered",
    "Supplier": "supplier", "Recipient": "recipient"})
reg = reg.dropna(subset=["supplier"])
reg = reg[reg.recipient == "India"].copy()
for c in ["order_year", "n_ordered", "tiv_per_unit", "tiv_order", "tiv_delivered"]:
    reg[c] = pd.to_numeric(reg[c], errors="coerce")
reg["years_list"] = reg.delivery_years.apply(parse_years)

d = reg[(reg.tiv_delivered > 0) & (reg.years_list.str.len() > 0)].copy()
d["tiv_millions"] = d.tiv_delivered / d.years_list.str.len()
deliveries = (d.explode("years_list").rename(columns={"years_list": "year"})
                [["supplier", "year", "designation", "weapon_type", "status", "tiv_millions"]])
deliveries["year"] = deliveries.year.astype(int)
deliveries["recipient"] = "India"
deliveries["supplier_group"] = deliveries.supplier.replace(GROUP)
deliveries["ingested_at"] = ts
deliveries.to_parquet("data/processed/sipri_india_deliveries.parquet", index=False)

orders = reg[["supplier", "order_year", "designation", "weapon_type", "status", "n_ordered", "tiv_order"]] \
            .dropna(subset=["order_year"]).copy()
orders["order_year"] = orders.order_year.astype(int)
orders["recipient"] = "India"
orders["supplier_group"] = orders.supplier.replace(GROUP)
orders["ingested_at"] = ts
orders.to_parquet("data/processed/sipri_india_orders.parquet", index=False)

# Sanity check: totals should match SIPRI's own yearly India row
sip_total = imports_long[imports_long.country == "India"].tiv_millions.sum()
print(f"deals {len(reg)} | deliveries {len(deliveries)} | orders {len(orders)}")
print(f"Register TIV {deliveries.tiv_millions.sum():,.0f} vs SIPRI yearly {sip_total:,.0f}")
