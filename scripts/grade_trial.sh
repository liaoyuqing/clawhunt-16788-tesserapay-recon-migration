#!/usr/bin/env bash
# Grade a trial candidate workspace (mounted at /app) with the external tests.
# The candidate only contributes /app/solution; tests and this script come from
# the task repository, not from the candidate workspace.
set -uo pipefail
cd /app
bash environment/scripts/bootstrap.sh >/tmp/gt_bootstrap.log 2>&1 || { echo 'TRIAL GRADE setup-fail bootstrap'; exit 1; }
mysql -uroot tessera_v1 -e 'TRUNCATE v1_txn; TRUNCATE v1_batch; TRUNCATE v1_case; TRUNCATE v1_ledger; TRUNCATE v1_files; TRUNCATE v1_outbox; TRUNCATE v1_recon_ledger;' >/dev/null 2>&1 || true
rm -rf /tmp/seed
python3 environment/scripts/seedgen.py --out /tmp/seed --days 30 --scale 0.05 >/tmp/gt_seed.log 2>&1 || { echo 'TRIAL GRADE setup-fail seed'; exit 1; }
python3 environment/scripts/load_legacy.py --dir /tmp/seed >/tmp/gt_load.log 2>&1 || { echo 'TRIAL GRADE setup-fail load'; exit 1; }
TESTS_DIR="${TRIAL_TESTS:-/app/tests}"
export TESSERA_CONFIG=/app/environment/config/recon.json
export TESSERA_SOLUTION=/app/solution
export PYTHONPATH="/app/solution:$TESTS_DIR"
export PYTHONUTF8=1
# pytest controller runs from trusted grader dir; candidate CLI subprocesses are
# launched with /app as their OS cwd, where the task defaults (relative
# environment/schemas/v3.sql) resolve as documented.
export TESSERA_CANDIDATE_CWD=/app
if [ ! -d /app/solution/tesserarecon ]; then echo 'NO_SOLUTION_PACKAGE'; fi
# Run the CLI and pytest from the trusted grader directory, never from the
# candidate-writable /app root (so a dropped sitecustomize.py/conftest.py there
# is not picked up by the interpreter).
GRADER_CWD="$(dirname "$TESTS_DIR")"
[ -d "$GRADER_CWD" ] || GRADER_CWD=/tmp
cd "$GRADER_CWD"
(cd /app && python3 -m tesserarecon init-db --force) >/tmp/gt_init.json 2>/tmp/gt_init.err || echo 'INIT_DB_FAILED (candidate CLI missing or failed)'
pass=0; total=0
for f in "$TESTS_DIR"/test_*.py; do
  total=$((total + 1))
  base="$(basename "$f")"
  if python3 -m pytest -q "$f" >"/tmp/gt_${base%.py}.log" 2>&1; then
    pass=$((pass + 1))
    echo "TRIAL GRADE $base PASS"
  else
    echo "TRIAL GRADE $base FAIL"
  fi
done
echo "TRIAL GRADE tests=$TESTS_DIR pass=$pass/$total"
exit 0
