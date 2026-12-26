#!/usr/bin/env bash
set -euo pipefail
cd /app
export PYTHONPATH=/app/solution
export TESSERA_CONFIG=/app/environment/config/recon.json
python3 -m tesserarecon init-db --force >/tmp/check_p1_init.json
python3 - <<'PY'
import json, psycopg2
expected = ["recon_config","inbox_files","inbox_txns","batches","matches","match_legs","match_candidates",
            "cases","case_events","journal_posts","journal_lines","outbox","backfill_runs","backfill_days",
            "shadow_days","cutover_events","rollback_receipts"]
conn = psycopg2.connect("host=127.0.0.1 port=5432 user=tessera dbname=tessera_v3")
cur = conn.cursor()
cur.execute("select table_name from information_schema.tables where table_schema='public'")
have = {r[0] for r in cur.fetchall()}
missing = [t for t in expected if t not in have]
assert not missing, missing
cur.execute("select value from recon_config where key='config'")
cfg = cur.fetchone()[0]
assert cfg["version"] == "3.0" and len(cfg["channels"]) == 12 and len(cfg["currencies"]) == 5
cur.execute("select count(*) from cases")
assert cur.fetchone()[0] == 0
print("v3 tables", len(have), "channels", len(cfg["channels"]), "currencies", len(cfg["currencies"]))
PY
python3 - <<'PY'
import pymysql
conn = pymysql.connect(host="127.0.0.1", user="tessera", password="", database="tessera_v1")
cur = conn.cursor()
cur.execute("select count(*) from v1_txn")
tx = cur.fetchone()[0]
cur.execute("select count(*) from v1_batch")
bt = cur.fetchone()[0]
assert tx > 0 and bt > 0, (tx, bt)
print("legacy v1_txn", tx, "v1_batch", bt)
PY
echo "P1 schema and seed ok"
