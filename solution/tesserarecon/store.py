import os

import psycopg2
import psycopg2.extras

DEFAULT_PG_DSN = os.environ.get(
    "TESSERA_PG_DSN", "host=127.0.0.1 port=5432 user=tessera dbname=tessera_v3"
)


def connect(dsn=None):
    try:
        conn = psycopg2.connect(dsn or DEFAULT_PG_DSN)
    except psycopg2.Error as exc:
        raise SystemExit("E_DB: cannot connect to PostgreSQL: %s" % exc)
    conn.autocommit = False
    return conn


def dict_cursor(conn):
    return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


def table_exists(conn, name):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass(%s) IS NOT NULL", ("public." + name,))
        return cur.fetchone()[0]


def init_schema(conn, schema_path):
    if table_exists(conn, "recon_config"):
        raise RuntimeError("E_DB_EXISTS")
    try:
        with open(schema_path, encoding="utf-8") as fh:
            sql = fh.read()
    except OSError as exc:
        raise RuntimeError("cannot read schema %s: %s" % (schema_path, exc))
    with conn.cursor() as cur:
        cur.execute(sql)
    conn.commit()
