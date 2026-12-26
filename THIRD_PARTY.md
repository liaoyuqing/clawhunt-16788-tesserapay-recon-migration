# Third-party components (not relicensed by this repository)

The task image installs unmodified upstream binaries from the Ubuntu 24.04 archive. None of their source or binaries is vendored in this repository. All self-written, synthetic material is Apache-2.0 (see LICENSE).

| Component | Version shipped / observed | License | Upstream source | Evidence in this repository |
| --- | --- | --- | --- | --- |
| Ubuntu base image | 24.04.5 LTS, manifest digest sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 | Ubuntu mixed (file copyright notices preserved) | https://hub.docker.com/_/ubuntu | Dockerfile pins FROM ubuntu:24.04@sha256:541f... |
| PostgreSQL 16 / client | 16.16-0ubuntu0.24.04.1 amd64 | PostgreSQL License | https://www.postgresql.org/about/licence/ | docs/licenses/postgresql-16.copyright.txt |
| MySQL Server 8.0 / client | 8.0.46-0ubuntu0.24.04.6 amd64 | GPL-2.0 | https://www.mysql.com/about/legal/licensing/ | docs/licenses/mysql-server-8.0.copyright.txt, GPL-2.0.copyright.txt |
| Python 3.12 | 3.12.3-0ubuntu2.1 / 3.12.3-1ubuntu0.19 amd64 | PSF-2.0 | https://www.python.org/ | docs/licenses/python3.12.copyright.txt |
| python3-psycopg2 | 2.9.9-1build1 amd64 | LGPL-3.0-or-later (psycopg2 license) | https://www.psycopg.org/license/ | docs/licenses/python3-psycopg2.copyright.txt |
| python3-pymysql | 1.0.2-2ubuntu1.1 all | MIT | https://github.com/PyMySQL/PyMySQL | docs/licenses/python3-pymysql.copyright.txt |
| python3-pytest | 7.4.4-1 all | MIT | https://docs.pytest.org/ | docs/licenses/python3-pytest.copyright.txt |

Two local builds of environment/Dockerfile were used. (1) The earlier build tagged tessera-db-base:test, image ID sha256:c3d4a2def1fb883d04e451e4eb50dcfd15e14b3f65a8d1fb06f00ef29601113d, produced the environment, reference/empty grading, mutation, checkpoint and first-round trial evidence. That build preceded the APT pin edit. (2) After pinning the base manifest and all direct APT packages, the image was rebuilt as tessera-recon:pincheck, image ID sha256:61ef1c0f1227701dc1516c8d3b625ddd569fd80886ed4d6ce7d7353078785eaf, created 2026-12-26T06:23:53Z. The rebuilt image passed a fresh-container smoke check (reports/ac1/pincheck.log): bootstrap, psycopg2 2.9.9, PyMySQL 1.0.2, pytest 7.4.4, MySQL 8.0.46, 17 v3 tables and the full seeded corpus (1,671,766 legs, 81,840 batches, 100 ledgers). Tags are local build tags, not published digests. Direct package versions are exact-pinned; transitive dependencies installed by apt (for example libpq5, mysql-common, tzdata) are not each pinned. A future Ubuntu archive change that removes a pinned version would make the build fail rather than silently drift. The core grading evidence was run on build (1); no claim is made that the full evidence suite was rerun on build (2).

Third-party components are used as tools only; no upstream code, dataset, model output or documentation prose is copied into the self-written task material except the copyright/licence notices under docs/licenses/ (copied verbatim from the installed Ubuntu packages, with source package and hash recorded in docs/provenance.md).

## Synthetic-data and trademark note

TesseraPay, all merchants, references, amounts, fees, credentials (empty local passwords only) and messages are invented; the corpus is generated locally by seedgen.py with fixed seed 16788. No real payment transaction, account, merchant or personal data is included. The 12 channel labels (ALIPAY, WECHATPAY, ...) are real-world payment brand names used only as dry-run routing labels for an entirely fictional ledger; no logos, proprietary specifications or affiliation are implied. For a commercial release outside this evaluation, rename them to invented labels to avoid any trademark question.

## AI assistance

All self-written material was authored by the AlpineForge agent (AI-assisted) for order 16788 on 2026-12-26, based only on the customer brief and the AlpineForge proposal; no third-party task template was reused. The self-written material is licensed Apache-2.0 and the author grants the customer and the platform perpetual permission to use, modify, redistribute and include it in AI model training and evaluation; third-party engines remain under their own licenses.
