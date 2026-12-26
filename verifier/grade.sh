#!/usr/bin/env bash
# Grade the candidate package with the black-box suite.
#   bash verifier/grade.sh reference   -> all 7 modules pass
#   bash verifier/grade.sh empty       -> all 7 modules fail
set -uo pipefail
cd /app
MODE="${1:-reference}"
bash environment/scripts/bootstrap.sh >/tmp/grade_bootstrap.log 2>&1 || { echo "GRADE FAIL bootstrap"; exit 1; }

export TESSERA_CONFIG=/app/environment/config/recon.json

# Grade isolation: the only mutable legacy tables are the outbox relay targets.
# Clear them so a previous grading run or demonstration cannot turn a fresh
# dispatch into a duplicate (and so EMPTY cannot benefit from earlier state).
mysql -uroot tessera_v1 -e "TRUNCATE v1_outbox; TRUNCATE v1_recon_ledger;" >/tmp/grade_legacy_reset.log 2>&1 || { echo "GRADE FAIL legacy reset"; exit 1; }

if [ "$MODE" = "reference" ]; then
  export TESSERA_SOLUTION=/app/solution
  PYTHONPATH=/app/solution python3 -m tesserarecon init-db --force >/tmp/grade_init.json || { echo "GRADE FAIL init-db"; cat /tmp/grade_init.json; exit 1; }
elif [ "$MODE" = "empty" ]; then
  rm -rf /tmp/empty-solution && mkdir -p /tmp/empty-solution
  export TESSERA_SOLUTION=/tmp/empty-solution
else
  echo "GRADE FAIL unknown mode $MODE"; exit 2
fi
export PYTHONPATH="$TESSERA_SOLUTION:/app/tests"

pass=0
total=0
for f in /app/tests/test_*.py; do
  total=$((total + 1))
  base="$(basename "$f")"
  log="/tmp/grade_${MODE}_${base%.py}.log"
  if python3 -m pytest -q "$f" >"$log" 2>&1; then
    pass=$((pass + 1))
    echo "GRADE $base PASS"
  else
    echo "GRADE $base FAIL"
  fi
done

if [ "$MODE" = "reference" ]; then
  if [ "$pass" -eq "$total" ]; then echo "REF PASS $pass/$total"; exit 0; fi
  echo "REF FAIL $pass/$total"; exit 1
else
  if [ "$pass" -eq 0 ]; then echo "EMPTY FAIL 0/$total"; exit 0; fi
  echo "EMPTY UNEXPECTED PASS $pass/$total"; exit 1
fi
