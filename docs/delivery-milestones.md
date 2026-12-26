# Delivery milestones mapped to the AlpineForge proposal

The proposal named delivery phases P0..P8. The machine-checkable checkpoints in
checkpoints/checkpoints.json deliberately use the *candidate implementation*
milestones (toolchain, schema, ingest, match, cases, journal, outbox, backfill/
shadow, cutover) so a grader can execute them against a submission. This file
maps the proposal's delivery phases onto artifacts so both views are traceable.

| Proposal phase | Promise | Delivered artifact / evidence | Status on 2026-12-26 |
| --- | --- | --- | --- |
| P0 contract and fixtures | CLI/JSON/state contract, synthetic fixtures | TASK.md = instruction.md, task.toml, environment/config, environment/samples/inbox-sample.json, seedgen.py | Done |
| P1 versioning | v1 MySQL schema and PostgreSQL v3 schema | environment/schemas/v1.mysql.sql, environment/schemas/v3.sql, environment/scripts/init_v3.py, migration-plan.md | Done (v1 is schema + synthetic seed/legacy loader, not a runnable 9-module legacy service) |
| P2 outbox | dual-write relay with idempotent consumer | solution/tesserarecon/outbox.py, tests/test_05_outbox.py | Done single-process; 8 concurrent writers + kill -9 stress not run |
| P3 matching | multi-leg, net, fees, effective date, ambiguity candidates | solution/tesserarecon/matcher.py, tests/test_02_match.py | Done; candidate list and rules tested |
| P4 four-eyes / idempotent journal | optimistic version, reopen chain, append-only balanced postings | cases.py, journal.py, tests/test_03_cases.py, test_04_journal.py | Done; crash-after-commit tested by injected marker, not real SIGKILL |
| P5 backfill / shadow | 90-day resumable backfill, channel/day/currency count+net comparison | backfill.py, shadow.py, tests/test_06_backfill.py | Partial: backfill, watermark and net parity done; shadow gate compares net only, not count_diff/dup_case |
| P6 cutover / rollback | clean-streak gate, live switch, reverse rollback | cutover.py, tests/test_07_cutover.py | Partial: stage/live/rollback receipt + single-rollback guard done; no adjustments created in v2 and pushed back to v1 |
| P7 grading / seeds | verifier, 90-day seed, mutation campaign | verifier/*.sh, scripts/mutation_test.py, reports/ac1..ac3, full seed 1.67M legs/81,840 batches measured | Done; corpus is below the proposal estimate 2.4M rows/84k batches. Direct APT versions pinned and pinned image rebuilt + smoke checked (reports/ac1/pincheck.log); transitive packages unpinned and core grading not rerun on rebuilt image |
| P8 mutation / trials / audit / package | 18 mutants, 5 trials, 5 probes, provenance | reports/mutation.json, reports/audit/{probes,integrity,telemetry,trial-grades}.json, reports/trials/, docs/provenance.md, scripts/check_sources.py | Mutation and probes/telemetry done; trials run on host without network isolation, in containers that include repo docs/ but no solution/tests/verifier |

Known gaps are repeated in docs/risk-register.md and in the delivery work
directory's REVIEW.md with severity and evidence. No claim above is stronger
than the observed outputs.
