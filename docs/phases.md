# Milestone breakdown P0..P8

Each milestone is independently executable once its dependencies (listed in
`checkpoints/checkpoints.json`) have passed. Every checkpoint records UTC
start/finish, wall-clock duration, wait before start and token usage (0: these
are deterministic commands, not model calls) in `reports/checkpoints.json`.
The runner refuses to report a checkpoint PASS while any dependency is not PASS
(verdict `deps=ok` only when all dependency edges were satisfied in order).

| ID | Milestone / checkpoint | Depends on | Check command (inside task container) | Measured | Verdict |
| --- | --- | --- | --- | --- | --- |
| P0 | Toolchain and dual engines | — | `bash /app/checkpoints/check_p0.sh` | 1.236 s | PASS |
| P1 | v3 schema init and legacy seed presence | P0 | `bash /app/checkpoints/check_p1.sh` | 1.240 s | PASS |
| P2 | Inbox validation, canonical digest, idempotent ingest | P1 | `python3 -m pytest -q /app/tests/test_01_ingest.py -x` | 12.929 s | PASS |
| P3 | Matcher: direct, net reconstruction, short/over, multi-leg | P2 | `python3 -m pytest -q /app/tests/test_02_match.py -x` | 15.059 s | PASS |
| P4 | Case workflow: four-eyes, optimistic version, threshold, reopen chain | P3 | `python3 -m pytest -q /app/tests/test_03_cases.py -x` | 15.277 s | PASS |
| P5 | Balanced idempotent journal with crash recovery | P4 | `python3 -m pytest -q /app/tests/test_04_journal.py -x` | 13.957 s | PASS |
| P6 | Outbox exactly-once delivery to legacy MySQL | P5 | `python3 -m pytest -q /app/tests/test_05_outbox.py -x` | 17.042 s | PASS |
| P7 | Resumable backfill and shadow parity | P3 | `python3 -m pytest -q /app/tests/test_06_backfill.py -x` | 23.309 s | PASS |
| P8 | Cutover gate, live switch and rollback receipt | P7 | `python3 -m pytest -q /app/tests/test_07_cutover.py -x` | 5.979 s | PASS |

**Aggregate:** `PHASES PASS 9/9 deps=ok` (generated 2026-12-26T07:19:53.545235+00:00; sum of durations 106.028 s). This is the verifier-side rerun against final code inside `tessera-dev`; it is not a model trial's own progress log.

## What each milestone establishes

* **P0 Toolchain and dual engines** — `check_p0.sh`: PostgreSQL 16 and MySQL 8
  are both ready; psycopg2, PyMySQL, pytest importable. Fingerprint source:
  server versions printed in output.
* **P1 Schema and seed** — `check_p1.sh`: reference `init-db --force` applies
  17 tables; `recon_config` carries 12 channels and 5 currencies; the v1 legacy
  tables contain seeded rows. This asserts the predecessor fingerprint: a
  schema that is not freshly initialisable fails here.
* **P2 Inbox** — 8 black-box tests: validation, canonical digest, zero-decimal
  and float-regression parsing, leg-gap/foreign-batch rejection.
* **P3 Matcher** — 7 tests: direct, short, over, count mismatch, unique/ambiguous
  net reconstruction, refund sign, multi-leg sum.
* **P4 Cases** — 4 tests: four-eyes, stale optimistic version, adjustment cap,
  close/reopen chain, append-only trigger, unknown case.
* **P5 Journal** — 3 tests: balanced/idempotent posting, APPROVED-only posting,
  crash-after-commit recovery by idempotency key.
* **P6 Outbox** — 3 tests: legacy exactly-once, redelivery after lost ack, crash
  after MySQL commit without double ledger rows.
* **P7 Backfill + shadow** — 3 tests: backfill matches legacy with zero-diff
  shadow, guard/resume, crash resumes at watermark without duplicate matches.
* **P8 Cutover** — 2 tests: clean-streak gate refuses premature live/rollback;
  stage → live → rollback with receipt and single-rollback guard.

## Ordering and parallelism

Dependencies form a DAG (no cycles). The critical path is
P0 → P1 → P2 → P3 → P4 → P5 → P6 (solid/thick edges in
`docs/dependency-graph.svg`). After P3 the backfill/shadow line P7 → P8
(dashed edges) is independent of P4 → P5 → P6 and may run in parallel; in the
measured sequential run P7 (23.309 s) was the longest single checkpoint.

## Reproduce

```
docker exec tessera-dev bash /app/scripts/reset.sh
docker exec tessera-dev python3 /app/scripts/run_checkpoints.py
# or inside the task image: bash /app/checkpoints/run_all.sh
```
