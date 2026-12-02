# Data

No data files are committed. Raw files come from:

- **Military expenditure**: World Bank API (SIPRI-sourced), fetched automatically by
  `pipeline/01_collect_process_milex.py` and by the Lambda in `lambda/`.
- **Arms transfers**: download two CSVs from the SIPRI Arms Transfers Database
  (https://armstransfers.sipri.org) and save them as:
  - `sipri_arms_transfers.csv`  (Data -> Transfer data: Recipient = India, Imported weapons, year ranges 1990-1999, 2000-2009, 2010-2025)
  - `sipri_trade_register_india.csv`  (Data -> Transfer register: Recipient = India, 1990-2025)
  SIPRI's terms and conditions apply; the raw files are not redistributed here.
- **Events**: GDELT 2.0 export files (http://data.gdeltproject.org/gdeltv2/), fetched by
  `pipeline/03_gdelt_events.py`.
