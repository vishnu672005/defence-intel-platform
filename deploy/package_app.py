"""Zip the API + dashboard and upload to s3://<BUCKET>/deploy/app.zip (run from the repo root).
The EC2 instance pulls this zip on every service start.
Usage: BUCKET=your-bucket AWS_REGION=ap-southeast-2 python deploy/package_app.py
"""
import os, zipfile, boto3

BUCKET = os.environ["BUCKET"]
REGION = os.getenv("AWS_REGION", "ap-southeast-2")

with zipfile.ZipFile("app.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in ["app/__init__.py", "app/athena.py", "app/main.py", "dashboard.py", "requirements.txt"]:
        z.write(f, f)
boto3.client("s3", region_name=REGION).upload_file("app.zip", BUCKET, "deploy/app.zip")
print("uploaded deploy/app.zip")
