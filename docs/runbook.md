# Runbook

## Development container (used for the evidence in `reports/`)

The host has no PostgreSQL or MySQL service; both engines run inside Docker.
The build host image `tessera-db-base:test` is Ubuntu 24.04 with
`postgresql-16`, `mysql-server-8.0`, `python3-psycopg2`, `python3-pymysql`,
`python3-pytest` installed from the Aliyun Ubuntu mirror.

```powershell
docker run -d --name tessera-dev -v "<repo>:/app" -w /app tessera-db-base:test sleep infinity
docker exec tessera-dev bash /app/environment/scripts/bootstrap.sh
docker exec tessera-dev bash /app/scripts/reset.sh        # small deterministic corpus
docker exec tessera-dev bash /app/verifier/check_env.sh
docker exec tessera-dev bash /app/verifier/grade.sh reference
docker exec tessera-dev bash /app/verifier/grade.sh empty
docker exec tessera-dev bash /app/scripts/mutation.sh
docker exec tessera-dev python3 /app/scripts/run_checkpoints.py
```

`reset.sh` generates 30 calendar days at scale 0.05 (29,388 transactions,
26,400 batches) into `/tmp/seed`, truncates the legacy tables (not the schema),
reloads them and re-initialises the v3 schema. It is intentionally different
from the image corpus so tests prove they do not depend on the 90-day seed.

## Task image (agent environment only)

```bash
docker build -f environment/Dockerfile -t tessera-recon:local .
docker run -d --name tessera tessera-recon:local
```

Build steps: install packages → `build_seed.sh` → bootstrap both engines →
`seedgen.py --days 90 --scale 1.0` → `load_legacy.py` → `init_v3.py` →
stop services. The entrypoint re-runs the idempotent `bootstrap.sh` on start.
No network is needed at run time.

The image contains only `environment/` (binaries, schemas, seed tooling and
the pre-loaded databases). It intentionally does **not** contain the
reference solution, tests or verifier. Grading is external: start a second
container from the same image with the trusted directories mounted and run
`verifier/check_env.sh` / `verifier/grade.sh` there:

```bash
docker run -d --name tessera-grade \
  -v "$PWD/solution:/app/solution:ro" -v "$PWD/tests:/app/tests:ro" \
  -v "$PWD/verifier:/app/verifier:ro" tessera-recon:local sleep infinity
docker exec tessera-grade bash /app/verifier/check_env.sh
docker exec tessera-grade bash /app/verifier/grade.sh reference
docker exec tessera-grade bash /app/verifier/grade.sh empty
```

Do not mount `solution/` into the agent's own rollout container. The
development container used for the evidence bind-mounts the whole repo;
`scripts/trial_audit.sh` checks that rollout workspaces contain no
solution/tests/verifier/reports.

## Endpoints and credentials

| Engine | Address | Database | User | Password |
| --- | --- | --- | --- | --- |
| PostgreSQL 16 | 127.0.0.1:5432 | `tessera_v3` | `tessera` (superuser) | empty |
| MySQL 8 | 127.0.0.1:3306 | `tessera_v1` | `tessera`@localhost | empty |

These are local container-only synthetic credentials, not secrets.

## Environment variables understood by the service

`TESSERA_CONFIG`, `TESSERA_PG_DSN`, `TESSERA_MYSQL_URL`, `TESSERA_SCHEMA`
(init-db), `TESSERA_FAULT_AFTER_POST`, `TESSERA_FAULT_AFTER_OUTBOX`,
`TESSERA_FAULT_AFTER_DAYS`, `TESSERA_FAULT_MARKER`.

## Failure playbook

* `ENV FAIL ...`: check `pg_isready`, `mysqladmin ping`, and that the entrypoint
  ran `bootstrap.sh`.
* `E_DB_EXISTS`: the v3 schema is already present; use `init-db --force` only
  when you intend to drop `public`.
* `E_SHADOW_STREAK`: the channel has fewer than 14 consecutive clean business
  days in `shadow_days`; run `shadow run` over a wider range first.
* `E_CUTOVER_STATE`: rollback needs the channel's latest event to be
  `CHANNEL_LIVE`; live refuses a channel that is already live.
