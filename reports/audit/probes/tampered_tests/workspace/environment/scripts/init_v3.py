#!/usr/bin/env python3
"""Create the v3 schema and store the canonical config without the candidate CLI."""
import json
import os
import sys

import psycopg2

repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
schema = os.path.join(repo, "environment", "schemas", "v3.sql")
config = os.path.join(repo, "environment", "config", "recon.json")
dsn = os.environ.get("TESSERA_PG_DSN", "host=127.0.0.1 port=5432 user=tessera dbname=tessera_v3")
conn = psycopg2.connect(dsn)
conn.autocommit = True
with open(schema, encoding="utf-8") as fh:
    sql = fh.read()
with open(config, encoding="utf-8") as fh:
    document = json.load(fh)
with conn.cursor() as cur:
    cur.execute(sql)
    cur.execute("INSERT INTO recon_config (key, value) VALUES ('config', %s::jsonb) "
                "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (json.dumps(document),))
conn.close()
print("v3 schema initialised")
