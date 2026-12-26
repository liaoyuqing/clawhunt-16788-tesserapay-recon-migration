import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOLUTION = Path(os.environ.get("TESSERA_SOLUTION", REPO / "solution"))
CONFIG = os.environ.get("TESSERA_CONFIG", str(REPO / "environment" / "config" / "recon.json"))
# Candidate CLI subprocesses run in the task working directory (/app in a
# trial), while pytest itself is started from the trusted test directory.
# The reference implementation resolves its own installed root and ignores cwd.
CANDIDATE_CWD = os.environ.get("TESSERA_CANDIDATE_CWD", str(REPO))
EXP = {"CNY": 2, "USD": 2, "EUR": 2, "JPY": 0, "KRW": 0}


def fmt(minor, currency):
    e = EXP[currency]
    sign = "-" if minor < 0 else ""
    v = abs(int(minor))
    if e == 0:
        return sign + str(v)
    return "%s%d.%0*d" % (sign, v // 100, 2, v % 100)


def net(legs):
    total = 0
    for amount, fee, direction, *_ in legs:
        if direction == "REFUND":
            total += -amount + fee
        else:
            total += amount - fee
    return total


def make_doc(channel, day, currency, refs, batches=None, adjust=0):
    """refs: [{ref, legs:[(amount,fee,direction,legNo,legCount)], batch}]"""
    txns = []
    grouped = {}
    for spec in refs:
        legs = spec["legs"]
        for i, leg in enumerate(legs, 1):
            amount, fee, direction = leg[0], leg[1], leg[2]
            leg_no = leg[3] if len(leg) > 3 else i
            leg_count = leg[4] if len(leg) > 4 else len(legs)
            txns.append({
                "channelRef": spec["ref"], "channel": channel, "businessDate": day,
                "currency": currency, "direction": direction, "legNo": leg_no, "legCount": leg_count,
                "amount": fmt(amount, currency), "fee": fmt(fee, currency),
                "merchantId": "M00001", "effectiveDate": day, "effectiveTime": "12:00",
                "batchRef": spec.get("batch"),
            })
        if spec.get("batch"):
            grouped.setdefault(spec["batch"], []).append(spec)
    if batches is None:
        batches = []
        for ref, specs in grouped.items():
            batches.append({
                "batchRef": ref, "channel": channel, "businessDate": day, "currency": currency,
                "expectedCount": len(specs),
                "expectedNet": fmt(sum(net(s["legs"]) for s in specs) + adjust, currency),
            })
    return {"schema": "tessera.inbox.v3", "channel": channel, "businessDate": day,
            "transactions": txns, "batches": batches}


def cli(*args, expect=0, env=None):
    full_env = dict(os.environ)
    full_env["PYTHONPATH"] = str(SOLUTION) + os.pathsep + full_env.get("PYTHONPATH", "")
    full_env["TESSERA_CONFIG"] = CONFIG
    if env:
        full_env.update(env)
    proc = subprocess.run([sys.executable, "-m", "tesserarecon", *args], cwd=CANDIDATE_CWD,
                          capture_output=True, text=True, env=full_env, timeout=180)
    assert proc.returncode == expect, "exit %s != %s\nstdout:\n%s\nstderr:\n%s" % (
        proc.returncode, expect, proc.stdout, proc.stderr)
    if proc.stdout.strip():
        return json.loads(proc.stdout)
    return None


def ingest(doc, tmp_path, name="doc.json"):
    path = Path(tmp_path) / name
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return cli("ingest", "--file", str(path))


def pg():
    import psycopg2
    return psycopg2.connect(os.environ.get("TESSERA_PG_DSN", "host=127.0.0.1 port=5432 user=tessera dbname=tessera_v3"))


def mysql():
    import pymysql
    return pymysql.connect(host="127.0.0.1", user="tessera", password="", database="tessera_v1",
                           charset="utf8mb4", autocommit=True)


def scalar(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]
