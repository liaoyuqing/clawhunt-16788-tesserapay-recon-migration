#!/usr/bin/env bash
# Reset BOTH databases to a small deterministic corpus and an empty v3 schema.
# Used before the test suite / mutation campaign / checkpoints in the dev container.
set -euo pipefail
cd /app
export PYTHONPATH=/app/solution
export TESSERA_CONFIG=/app/environment/config/recon.json
rm -rf /tmp/seed
python3 /app/environment/scripts/seedgen.py --out /tmp/seed --days 30 --scale 0.05
mysql -uroot tessera_v1 <<'SQL'
TRUNCATE v1_txn;
TRUNCATE v1_batch;
TRUNCATE v1_case;
TRUNCATE v1_ledger;
TRUNCATE v1_files;
TRUNCATE v1_outbox;
TRUNCATE v1_recon_ledger;
SQL
python3 /app/environment/scripts/load_legacy.py --dir /tmp/seed
python3 -m tesserarecon init-db --force >/dev/null
echo "reset complete: $(python3 -c 'import json; m=json.load(open("/tmp/seed/manifest.json")); print(m["transactions"], m["batches"])')"
