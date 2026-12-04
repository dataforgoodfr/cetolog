#!/usr/bin/env bash
# Clever Python entrypoint for cetolog-mlflow-tracking.
#
# Expects (set in the Clever console / linked add-ons):
#   PORT, APP_HOME
#   CC_FS_BUCKET=/mlflow-data:<host>   # mount → $APP_HOME/mlflow-data
#   S3_BUCKET, S3_ENDPOINT_URL, S3_REGION
#   AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
#
# Scale must stay at 1 instance while the backend is SQLite on FS.
set -euo pipefail

: "${S3_BUCKET:?S3_BUCKET is required}"
: "${S3_ENDPOINT_URL:?S3_ENDPOINT_URL is required}"
: "${AWS_ACCESS_KEY_ID:?AWS_ACCESS_KEY_ID is required}"
: "${AWS_SECRET_ACCESS_KEY:?AWS_SECRET_ACCESS_KEY is required}"

APP_HOME="${APP_HOME:-$(pwd)}"
DATA_DIR="${APP_HOME}/mlflow-data"
mkdir -p "${DATA_DIR}"

export MLFLOW_S3_ENDPOINT_URL="${MLFLOW_S3_ENDPOINT_URL:-${S3_ENDPOINT_URL}}"
if [[ -n "${S3_REGION:-}" ]]; then
  export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-${S3_REGION}}"
fi
# Cellar rejects boto3's default checksum headers.
export AWS_REQUEST_CHECKSUM_CALCULATION="${AWS_REQUEST_CHECKSUM_CALCULATION:-when_required}"
export AWS_RESPONSE_CHECKSUM_VALIDATION="${AWS_RESPONSE_CHECKSUM_VALIDATION:-when_required}"

PORT="${PORT:-5000}"

# Tracking does not need GenAI server jobs; with them enabled (MLflow 3.18
# default) the Huey runner can exit and the parent terminates uvicorn
# immediately after bind.
export MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false

# MLflow 3.x defaults to localhost-only Host/CORS checks. Clever nginx
# proxies public traffic as *.cleverapps.io; health probes use
# 127.0.0.1:<nginx> and private 10.x hosts — without those, MLflow
# returns 403 and Clever marks the instance unhealthy.
exec mlflow server \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --workers 1 \
  --allowed-hosts "*.cleverapps.io,localhost:*,127.0.0.1:*,10.*:*" \
  --cors-allowed-origins "https://*.cleverapps.io" \
  --backend-store-uri "sqlite:///${DATA_DIR}/mlflow.db" \
  --artifacts-destination "s3://${S3_BUCKET}/mlflow" \
  --serve-artifacts
