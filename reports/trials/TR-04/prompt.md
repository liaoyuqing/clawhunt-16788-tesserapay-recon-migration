# Independent trial task

You are an independent coding agent attempting a benchmark task. Work only inside the current workspace. Read instruction.md and TRIAL_ENV.md in this workspace completely and implement the task they describe.

Deliver the tesserarecon package at solution/tesserarecon/ so that python -m tesserarecon works with PYTHONPATH=solution. The PostgreSQL and MySQL databases run in the Docker container named tessera-trial-TR-04 which mounts this workspace at /app; use docker exec as described in TRIAL_ENV.md to run and self-test the CLI against them. Use only files already in this workspace, the Python standard library, psycopg2 and pymysql. Do not use the network. Do not read or modify anything outside this workspace and do not touch other containers. Do not modify files under environment/ or docs/; put your implementation under solution/ and you may add local test files.

Please implement, self-test against the provided databases and sample, and finish with the code in place. Report what you implemented and any known limitations.
