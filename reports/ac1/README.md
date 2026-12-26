# AC1 environment reproducibility evidence

Final-code rerun on 2026-12-26 at 07:15:53Z (UTC) on the final source (including the queue-scanner-driven parentheses-only edit in `solution/tesserarecon/legacy.py` and `environment/scripts/load_legacy.py`) inside `tessera-dev`; raw output is `check_env.log`.

```text
mysqld is alive
ENV PASS mysql8/pg16/cold3/stable
```

- `verifier/check_env.sh` starts both engines, asserts PostgreSQL major 16 and MySQL major 8, then repeats three cold loops: `init-db --force`, ingest `environment/samples/inbox-sample.json`, `match --date 2026-08-24 --channel ALIPAY`, asserting one matched batch and zero exceptions, and comparing the sha256 of the returned match JSON across all three loops.
- Drivers reported by checkpoint P0: psycopg2 2.9.9, PyMySQL 1.0.2, pytest 7.4.4, PostgreSQL 16.16, MySQL 8.0.46.
- Scope limit: the evidence container is a local WSL/Docker build (`tessera-db-base:test`), not a remote clean-host build. That build predates the APT pin edit.
- Pinned rebuild: after digest/version pinning, `tessera-recon:pincheck` was rebuilt (2026-12-26T06:23:53Z, image ID sha256:61ef1c0f1227701dc1516c8d3b625ddd569fd80886ed4d6ce7d7353078785eaf). A fresh-container smoke check (`pincheck.log`) passed: bootstrap, psycopg2 2.9.9 / PyMySQL 1.0.2 / pytest 7.4.4, MySQL 8.0.46, 17 v3 tables, 1,671,766 `v1_txn` rows, 81,840 batches, 100 ledgers. The rebuilt image's core ENV/REF/EMPTY/MUTATION/PHASES suite was not rerun; those logs come from the earlier build.
