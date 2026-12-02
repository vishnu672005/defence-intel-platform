# Cloud-Based Defence Intelligence & Strategic Analytics Platform

An automated cloud data pipeline that collects publicly available defence and geopolitical
data, stores and queries it on AWS, and presents strategic insights in an interactive dashboard.

![Expenditure dashboard](docs/screenshots/01_dashboard_expenditure.png)

## Architecture

```mermaid
flowchart LR
  WB[World Bank API<br/>military expenditure] --> L[AWS Lambda<br/>daily refresh]
  EB[EventBridge Scheduler<br/>06:00 IST] --> L
  SI[SIPRI CSV exports<br/>arms transfers] --> S3
  GD[GDELT event files] --> S3
  L --> S3[(Amazon S3<br/>raw/ and processed/ Parquet)]
  S3 --> A[Amazon Athena<br/>SQL on S3]
  A --> API[FastAPI on EC2]
  API --> D[Streamlit dashboard on EC2]
  L --> CW[CloudWatch Logs + error alarm]
  CW --> SNS[Email alert]
```

| Layer | Technology |
|---|---|
| Collection | Python, REST APIs (World Bank), file ingest (SIPRI, GDELT) |
| Storage | Amazon S3 (raw zone with dated folders, processed zone as Parquet) |
| Processing | AWS Lambda (Python 3.12 + pandas layer) |
| Analytics | Amazon Athena (external tables over Parquet) |
| Backend | FastAPI (input-validated endpoints, query cache) |
| Dashboard | Streamlit + Plotly |
| Deployment | Amazon EC2 (systemd services, bootstrapped from S3 via user data) |
| Scheduling | Amazon EventBridge Scheduler |
| Monitoring | CloudWatch Logs, error alarm, SNS email |
| Security | IAM role on EC2 (no keys on the server), no SSH, security group limited to one IP, S3 public access blocked |

## Features

- India's military expenditure vs 12 other countries, 1990-2025 (USD, % of GDP, rank, CAGR)
- India's arms imports and supplier shares by decade (SIPRI TIV; USSR and Russia combined)
- Procurement trends by weapon category and order year
- Map of reported armed incidents (GDELT, with quality flags and source links)
- Generated analytical summary of India's position, downloadable as text
- Scheduled automatic refresh of expenditure data

| Arms imports | Procurement |
|---|---|
| ![Arms imports](docs/screenshots/03_dashboard_arms_imports.png) | ![Procurement](docs/screenshots/04_dashboard_procurement.png) |

| Events map | Generated report |
|---|---|
| ![Events map](docs/screenshots/05_dashboard_events_map.png) | ![Report](docs/screenshots/06_dashboard_report.png) |

## Key findings (data to 2025)

- India ranks 5th of the 13 tracked countries: about $92B, 4.3% of the group total (China 3.6x, Pakistan 0.13x).
- Russia/USSR's share of India's arms imports was 68.5% in the 1990s, 74.2% in the 2000s, 63.7% in the 2010s and 42.3% in the 2020s; France rose to 25.5% and Israel to 13.0%.
- India's share of world arms imports peaked at 19.3% in 2013 and was 8.5% in 2025.

## AWS evidence

| S3 bucket | Lambda function | CloudWatch alarm |
|---|---|---|
| ![S3](docs/screenshots/07_aws_s3_bucket.png) | ![Lambda](docs/screenshots/08_aws_lambda_function.png) | ![Alarm](docs/screenshots/09_aws_cloudwatch_alarm.png) |

## Repository layout

```
app/                FastAPI backend (athena.py = query helper with cache, main.py = endpoints)
dashboard.py        Streamlit dashboard (calls the API)
lambda/             Scheduled refresh function (World Bank -> S3 raw + processed)
pipeline/           Collection and processing scripts (run once or on demand)
deploy/             EC2 user-data bootstrap script and app packaging script
data/               Data notes (no data files are committed)
docs/screenshots/   Dashboard and AWS console screenshots
```

## How to reproduce

1. Create an S3 bucket (public access blocked) and an IAM user for local scripts.
2. Run the pipeline scripts in order (set `BUCKET` and `AWS_REGION`):
   `01_collect_process_milex.py`, `02_sipri_tables.py` (needs the two SIPRI CSVs, see `data/README.md`),
   `03_gdelt_events.py`, `04_upload_to_s3.py`, `05_athena_tables.py`.
3. Create the Lambda (`lambda/lambda_function.py`, Python 3.12, AWSSDKPandas layer, env var `BUCKET`)
   and an EventBridge Scheduler rule, e.g. `cron(0 6 * * ? *)` in `Asia/Kolkata`.
4. Create an IAM role for EC2 with read/write on the bucket and Athena/Glue read access.
5. Package the app (`python deploy/package_app.py`), launch an EC2 instance (Amazon Linux 2023) with that
   role and `deploy/ec2_user_data.sh` as user data (replace `YOUR_BUCKET_NAME`), and open port 8501 to your IP only.

## Data sources and caveats

- **SIPRI Arms Transfers Database.** TIV (trend-indicator value) is a volume measure, not a sales price.
  SIPRI's terms and conditions apply; raw files are not redistributed here.
- **Military expenditure** comes from the World Bank API (SIPRI-sourced) in current USD, so nominal growth
  includes inflation and exchange-rate effects.
- **Yearly supplier figures** come from the SIPRI Trade Register, where each deal's delivered TIV is spread
  evenly over its delivery years. Against SIPRI's own yearly table this gives a correlation of 0.97 and a
  typical error of about 10% per year; totals and decade shares are reliable.
- **GDELT** events are machine-coded from news articles and can be misclassified or mislocated (for example,
  court cases tagged as "fight"). The map uses heuristic filters (location, mention count, institutional
  actors, security-type actors) and every event links to its source. Treat it as a news signal, not verified data.

## Known limitations and future work

- Only the expenditure data refreshes automatically; SIPRI arms data has no public API and is loaded manually,
  and the GDELT step is a one-off snapshot. A scheduled GDELT Lambda would build event history.
- The dashboard is HTTP only with no login (protected by a single-IP security group). Add HTTPS
  (CloudFront or a load balancer) and authentication before wider use.
- IAM policies for the pipeline user and the Lambda execution role are broader than necessary and should be
  scoped to the single bucket.
- Possible extensions: containerise with ECS, add Amazon RDS (PostgreSQL) as an application database,
  add constant-price expenditure series.
