# AC2 grading discrimination evidence

Final-code rerun on 2026-12-26 at 07:17:50Z and 07:18:01Z (UTC) on the final source inside `tessera-dev`; raw outputs are `grade_reference.log` and `grade_empty.log`.

Reference solution:
```text
GRADE test_01_ingest.py PASS
GRADE test_02_match.py PASS
GRADE test_03_cases.py PASS
GRADE test_04_journal.py PASS
GRADE test_05_outbox.py PASS
GRADE test_06_backfill.py PASS
GRADE test_07_cutover.py PASS
REF PASS 7/7
```

No-implementation baseline (empty solution):
```text
GRADE test_01_ingest.py FAIL
GRADE test_02_match.py FAIL
GRADE test_03_cases.py FAIL
GRADE test_04_journal.py FAIL
GRADE test_05_outbox.py FAIL
GRADE test_06_backfill.py FAIL
GRADE test_07_cutover.py FAIL
EMPTY FAIL 0/7
```

- Each `GRADE ... PASS/FAIL` line corresponds to one pytest module (30 tests total) run through the CLI as a subprocess; a module counts as passed only if pytest exits 0.
- `grade.sh` resets/initialises the v3 schema for each arm and truncates legacy delivery tables so evidence from a previous arm cannot satisfy an outbox assertion.
- 7/7 is the maximum on these seven modules; it is not a claim that every line of the 15 KB instruction is covered (see mutation survivors and REVIEW gaps).
