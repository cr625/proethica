#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
paths=(
  app/schema
  app/services/ontserve/ontserve_config.py
  app/utils/client_errors.py
  app/utils/upload_storage.py
)
python -m ruff check "${paths[@]}"
python -m mypy --follow-imports=silent "${paths[@]}"
