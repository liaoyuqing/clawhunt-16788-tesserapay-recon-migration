# tessera-recon

Harbor-style task package for **TesseraPay reconciliation v1 → v3 migration**
(order 16788, author AlpineForge). All parties, merchants, references, amounts
and messages are synthetic.

## Layout

| Path | Purpose |
| --- | --- |
| `TASK.md`, `instruction.md` | Task contract (identical copies): CLI, JSON shapes, state machine, money rules, crash hooks. |
| `task.toml` | Harbor metadata: expert difficulty, offline environment, 4 CPU / 4 GB / 16 GB. |
| `environment/` | Dockerfile, dual-engine bootstrap, MySQL v1 and PostgreSQL v3 schemas, config, deterministic seed generator, 90-day synthetic corpus layout. |
| `solution/tesserarecon/` | Reference implementation (Python 3.12, psycopg2, pymysql). |
| `tests/` | 7 black-box pytest modules (30 tests). |
| `verifier/` | `check_env.sh` (cold-start stability) and `grade.sh reference|empty`. |
| `checkpoints/` | P0..P8 milestone definitions and probes; dependency metadata. |
| `scripts/` | Test reset, mutation campaign, checkpoint runner, trial grading, audit/provenance checks. |
| `docs/` | Migration plan, runbook, inventory, risk register, milestone breakdown, dependency graph, provenance. |
| `reports/` | Actual run evidence: `ac1`..`ac6`, `trials/`, `audit/`, `mutation.json`, `checkpoints.json`. |

## Build and run

The agent-side image is built from the repository root:

```
docker build -f environment/Dockerfile -t tessera-recon:local .
docker run -d --name tessera tessera-recon:local
```

The image deliberately contains **only** the agent environment
(`environment/`, the pre-loaded synthetic `tessera_v1`/v3 databases and both
engine binaries). It does not contain `solution/`, `tests/`, `verifier/`,
`checkpoints/`, `scripts/` or `reports/`, so an agent inside it cannot read
the reference answer or grading tests. This mirrors Harbor, where the
grader and tests are external to the agent rollout and applied afterwards.

To grade, use a second container from the same image with the trusted
directories mounted read-only:

```
docker run -d --name tessera-grade \
  -v "$PWD/solution:/app/solution:ro" -v "$PWD/tests:/app/tests:ro" \
  -v "$PWD/verifier:/app/verifier:ro" tessera-recon:local sleep infinity
docker exec tessera-grade bash /app/verifier/check_env.sh       # ENV PASS mysql8/pg16/cold3/stable
docker exec tessera-grade bash /app/verifier/grade.sh reference # REF PASS 7/7
docker exec tessera-grade bash /app/verifier/grade.sh empty     # EMPTY FAIL 0/7
```

`grade.sh empty` uses `/tmp/empty-solution` with an empty `PYTHONPATH`, i.e.
the initial state without the new CLI. The checkpoint/mutation/trial evidence
in `reports/` was produced in a development container that bind-mounted the
whole repository at `/app`; see `docs/runbook.md`, `reports/ac1/`..`reports/ac6/`
and `REVIEW.md` (in the delivery work directory) for exactly what was executed
on the build host and which proposal promises remain gaps.
