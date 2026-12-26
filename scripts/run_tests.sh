#!/usr/bin/env bash
set -euo pipefail
cd /app
export PYTHONPATH=/app/solution:/app/tests
export TESSERA_CONFIG=/app/environment/config/recon.json
export TESSERA_SOLUTION=/app/solution
exec python3 -m pytest -q tests "$@"
