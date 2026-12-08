#!/usr/bin/env bash
# Regenerate requirements.txt from uv.lock (group mlflow-tracking).
# Clever pip mode installs this file under CC_APP_FOLDER=ml/tracking.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "${ROOT}"

uv export \
  --frozen \
  --no-emit-project \
  --no-default-groups \
  --only-group mlflow-tracking \
  --no-hashes \
  --no-annotate \
  -o ml/tracking/requirements.txt
