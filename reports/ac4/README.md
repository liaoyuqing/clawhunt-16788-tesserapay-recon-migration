# AC4 milestone checkpoints evidence

Final-code rerun of `checkpoints/run_all.sh` on 2026-12-26, `generatedAt=2026-12-26T07:19:53.545235+00:00` on the final source; raw log `checkpoints_run.log`, machine report `checkpoints.json` (copied from `reports/checkpoints.json`: verdict PASS, passed=9/9, depsOk=true).

```text
CHECKPOINT P0 PASS 1.2s
CHECKPOINT P1 PASS 1.2s
CHECKPOINT P2 PASS 12.9s
CHECKPOINT P3 PASS 15.1s
CHECKPOINT P4 PASS 15.3s
CHECKPOINT P5 PASS 14.0s
CHECKPOINT P6 PASS 17.0s
CHECKPOINT P7 PASS 23.3s
CHECKPOINT P8 PASS 6.0s
PHASES PASS 9/9 deps=ok
```

Exact `durationSeconds`: P0 1.236, P1 1.240, P2 12.929, P3 15.059, P4 15.277, P5 13.957, P6 17.042, P7 23.309, P8 5.979 (sum 106.028 s; waitBeforeSeconds all 0.0; tokenUsage all 0).

- Every checkpoint records startedAt, finishedAt, durationSeconds, waitBeforeSeconds, tokenUsage=0 (deterministic local assertions do not consume model tokens), dependency list/status, verdict, and output tail.
- P0 toolchain -> P1 v3 schema and legacy seed -> P2 ingest -> P3 match -> P4 cases -> P5 journal -> P6 outbox -> P7 backfill -> P8 cutover/shadow. P7 depends on P3 (not P6); the runner executed all nine in order after resetting to a deterministic 30-day 0.05-scale corpus.
- These are verifier-side milestone checks, not checkpoints written by the reference agent during a model trial. The graph is in `docs/dependency-graph.svg`.
