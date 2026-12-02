#!/bin/bash
# EC2 "User data" (Amazon Linux 2023). Replace YOUR_BUCKET_NAME and the region below.
# The first line must be exactly "#!/bin/bash" or cloud-init ignores the whole script.
exec > >(tee /var/log/defence-setup.log) 2>&1
set -x

# 1 GB swap so small instances can install pandas and streamlit
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

dnf install -y python3.11 python3.11-pip
mkdir -p /opt/defence

# refresh script: pulls the latest app.zip from S3 (runs on every service start)
cat > /opt/defence/refresh.sh <<'REFRESH'
#!/bin/bash
aws s3 cp s3://YOUR_BUCKET_NAME/deploy/app.zip /opt/defence/app.zip --region ap-southeast-2
python3.11 -m zipfile -e /opt/defence/app.zip /opt/defence/
REFRESH
chmod +x /opt/defence/refresh.sh
/opt/defence/refresh.sh

python3.11 -m pip install --no-cache-dir -r /opt/defence/requirements.txt

cat > /etc/systemd/system/defence-api.service <<'API'
[Unit]
Description=Defence Intelligence API
After=network-online.target
Wants=network-online.target
[Service]
WorkingDirectory=/opt/defence
Environment=HOME=/root
Environment=AWS_REGION=ap-southeast-2
Environment=ATHENA_DB=defence_intel
Environment=ATHENA_OUTPUT=s3://YOUR_BUCKET_NAME/athena-results/
ExecStartPre=/opt/defence/refresh.sh
ExecStart=/usr/bin/python3.11 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
[Install]
WantedBy=multi-user.target
API

cat > /etc/systemd/system/defence-dashboard.service <<'DASH'
[Unit]
Description=Defence Intelligence Dashboard
After=defence-api.service
[Service]
WorkingDirectory=/opt/defence
Environment=HOME=/root
Environment=API_URL=http://127.0.0.1:8000
ExecStart=/usr/bin/python3.11 -m streamlit run /opt/defence/dashboard.py --server.port 8501 --server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false
Restart=always
[Install]
WantedBy=multi-user.target
DASH

systemctl daemon-reload
systemctl enable --now defence-api defence-dashboard
echo "SETUP FINISHED"
