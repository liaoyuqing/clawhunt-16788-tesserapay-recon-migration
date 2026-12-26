#!/usr/bin/env bash
# One-shot milestone gate: fresh small corpus, then P0..P8 in dependency order.
set -euo pipefail
cd /app
bash /app/scripts/reset.sh
exec python3 /app/scripts/run_checkpoints.py
