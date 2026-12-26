#!/usr/bin/env bash
# Image build step: start both engines, create the 90-day synthetic corpus,
# load the legacy MySQL tables and initialise the empty v3 schema.
set -euo pipefail
cd /app
bash environment/scripts/bootstrap.sh
python3 environment/scripts/seedgen.py --out /seed --days 90 --scale 1.0
python3 environment/scripts/load_legacy.py --dir /seed
python3 environment/scripts/init_v3.py
python3 - <<'PY'
import json
m = json.load(open('/seed/manifest.json'))
print("seed manifest: transactions=%d batches=%d files=%d" % (m["transactions"], m["batches"], m["inbox_files"]))
PY
pg_ctlcluster 16 main stop || true
service mysql stop || true
