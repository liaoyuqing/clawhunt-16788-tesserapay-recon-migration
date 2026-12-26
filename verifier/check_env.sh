#!/usr/bin/env bash
# Reference environment checkpoint. Runs three cold initialisations and a tiny
# ingest/match cycle, then proves the three runs produced identical results.
set -euo pipefail
cd /app
bash environment/scripts/bootstrap.sh >/tmp/check_env_bootstrap.log 2>&1

fail() { echo "ENV FAIL $*"; exit 1; }

pg_isready -q || fail "postgres not ready"
mysqladmin ping --silent || fail "mysql not ready"
pg_ver="$(psql -h 127.0.0.1 -U tessera -d tessera_v3 -tAc 'show server_version' | cut -d. -f1 | tr -d ' ')"
my_ver="$(mysql -N -B -utessera -e 'select version()' | cut -d. -f1)"
[ "$pg_ver" = "16" ] || fail "pg major $pg_ver"
[ "$my_ver" = "8" ] || fail "mysql major $my_ver"

export PYTHONPATH=/app/solution
export TESSERA_CONFIG=/app/environment/config/recon.json
sample="/app/environment/samples/inbox-sample.json"
hashes=""
for i in 1 2 3; do
  python3 -m tesserarecon init-db --force >/tmp/check_env_init_$i.json
  python3 -m tesserarecon ingest --file "$sample" >/tmp/check_env_ingest_$i.json
  python3 -m tesserarecon match --date 2026-08-24 --channel ALIPAY >/tmp/check_env_match_$i.json
  python3 - "$i" <<'PY'
import json, sys
i = sys.argv[1]
match = json.load(open("/tmp/check_env_match_%s.json" % i))
ing = json.load(open("/tmp/check_env_ingest_%s.json" % i))
assert ing["transactions"] == 2 and ing["batches"] == 1 and ing["duplicate"] is False, ing
assert match["matched"] == 1 and match["exceptions"] == 0, match
PY
  h="$(sha256sum /tmp/check_env_match_$i.json | cut -d' ' -f1)"
  hashes="$hashes $h"
done
set -- $hashes
[ "$1" = "$2" ] && [ "$2" = "$3" ] || fail "cold runs are not stable: $hashes"

echo "ENV PASS mysql8/pg16/cold3/stable"
