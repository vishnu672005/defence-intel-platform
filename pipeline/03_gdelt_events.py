"""Fetch GDELT 2.0 event files, keep conflict-type events involving India / China / Pakistan,
and add quality flags. Output: data/processed/geo_events.parquet

GDELT is coded automatically from news text: events can be misclassified or mislocated, so
rows are never dropped by the quality rules. They are only flagged (see is_armed_incident).
"""
import io, zipfile, requests
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, timezone

COLS = {1: "date", 5: "actor1_code", 6: "actor1_name", 7: "actor1_country",
        15: "actor2_code", 16: "actor2_name", 17: "actor2_country",
        26: "event_code", 28: "event_root", 30: "goldstein", 31: "num_mentions",
        34: "avg_tone", 52: "location", 53: "location_country",
        56: "lat", 57: "lon", 60: "source_url"}
# CAMEO root codes: 14 protest, 15 force posture, 17 coerce, 18 assault, 19 fight, 20 mass violence
ROOT_NAMES = {14: "Protest", 15: "Exhibit force posture", 17: "Coerce",
              18: "Assault", 19: "Fight", 20: "Mass violence"}
FOCUS = {"IND", "CHN", "PAK"}


def fetch_slot(ts):
    r = requests.get(f"http://data.gdeltproject.org/gdeltv2/{ts}.export.CSV.zip", timeout=60)
    if r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]), sep="\t", header=None, dtype=str,
                          on_bad_lines="skip", usecols=list(COLS))
    return raw.rename(columns=COLS)


# one 15-minute file every 3 hours for the last 3 days
end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
slots = [(end - timedelta(hours=3 * i)).strftime("%Y%m%d%H%M%S") for i in range(24)]
parts = []
for ts in slots:
    try:
        p = fetch_slot(ts)
        if p is not None:
            parts.append(p)
    except Exception as e:
        print("skip", ts, type(e).__name__)
assert parts, "No GDELT files could be downloaded"
ev = pd.concat(parts, ignore_index=True)

for c in ["lat", "lon", "goldstein", "event_root"]:
    ev[c] = pd.to_numeric(ev[c], errors="coerce")
assert ev.lat.between(-90, 90).mean() > 0.5 and ev.event_root.between(1, 20).mean() > 0.9, "column mapping looks wrong"

ev = ev.dropna(subset=["lat", "lon"])
ev = ev[ev.event_root.isin(ROOT_NAMES)]
ev = ev[ev.actor1_country.isin(FOCUS) | ev.actor2_country.isin(FOCUS) | ev.location_country.isin(["IN", "CH", "PK"])]
ev["event_type"] = ev.event_root.astype(int).map(ROOT_NAMES)
ev["date"] = pd.to_datetime(ev.date, format="%Y%m%d", errors="coerce").dt.date.astype(str)
ev["num_mentions"] = pd.to_numeric(ev.num_mentions, errors="coerce")
ev["avg_tone"] = pd.to_numeric(ev.avg_tone, errors="coerce")
ev = ev.drop_duplicates(subset=["date", "lat", "lon", "event_code", "source_url"])
ev["ingested_at"] = datetime.now(timezone.utc).isoformat()

# ---- quality flags ----
ev["in_focus_region"] = ev.location_country.isin(["IN", "PK", "CH"])
ev["is_violent"] = ev.event_root.isin([18, 19, 20])
names = (ev.actor1_name.fillna("") + " | " + ev.actor2_name.fillna("")).str.upper()
codes = (ev.actor1_code.fillna("") + " " + ev.actor2_code.fillna("")).str.upper()
ev["is_institutional"] = (names.str.contains(r"COURT|JUDGE|JUSTICE|PARLIAMENT|REGULATOR|COMMISSION|TRIBUNAL|MINISTER|LEGISLAT|ASSEMBLY")
                          | codes.str.contains(r"JUD|LEG"))
ev["is_violent_clean"] = ev.is_violent & ~ev.is_institutional
ev["map_quality"] = np.where(ev.in_focus_region & (ev.num_mentions >= 2), "high", "low")
sec = r"COP|MIL|REB|INS|SPY|CRM|SEP|RAD|UAF"   # police, military, rebels, insurgents, spies, criminals, separatists, radicals
ev["has_security_actor"] = (ev.actor1_code.fillna("").str.upper().str.contains(sec)
                            | ev.actor2_code.fillna("").str.upper().str.contains(sec))
ev["is_armed_incident"] = ev.is_violent_clean & ev.has_security_actor & ev.in_focus_region

ev.to_parquet("data/processed/geo_events.parquet", index=False)
print(ev.shape, "| armed incidents:", int(ev.is_armed_incident.sum()))
