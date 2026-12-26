#!/usr/bin/env bash
# Run the 18-mutant campaign. A mutant is KILLED only when the targeted test
# module exits non-zero before the timeout; a timeout is reported separately
# and never counts as a kill.
set -euo pipefail
cd /app
export TESSERA_CONFIG=/app/environment/config/recon.json
export PYTHONPATH=/app/solution:/app/tests
bash /app/scripts/reset.sh >/tmp/mutation_reset.log 2>&1
python3 /app/scripts/mutation_test.py
