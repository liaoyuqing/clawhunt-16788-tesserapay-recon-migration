import hashlib
import os
from datetime import date, timedelta

import psycopg2.extras

from .errors import CliError
from .legacy import connect as legacy_connect
from .matcher import run_match


def _day_list(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _run_row(conn, start, end, resume):
    with conn.cursor() as cur:
        cur.execute("SELECT run_id, watermark, status, days_done FROM backfill_runs WHERE from_date=%s AND to_date=%s",
                    (start, end))
        row = cur.fetchone()
        if row is None:
            cur.execute("INSERT INTO backfill_runs (from_date, to_date, status) VALUES (%s,%s,'RUNNING') RETURNING run_id",
                        (start, end))
            conn.commit()
            return cur.fetchone()[0], None, "RUNNING", 0
    if not resume:
        raise CliError("E_BACKFILL_STATE", "a backfill run for %s..%s already exists; pass --resume" % (start, end), 4)
    return row[0], row[1], row[2], row[3]


def run(conn, cfg, start, end, mysql_url=None, resume=False):
    if start > end:
        raise CliError("E_RANGE", "--from must not be after --to", 2)
    run_id, watermark, status, days_done = _run_row(conn, start, end, resume)
    if status == "DONE":
        return {"kind": "BACKFILL", "runId": run_id, "status": "DONE", "daysDone": days_done,
                "watermark": watermark.isoformat() if watermark else None, "alreadyComplete": True}
    try:
        lconn = legacy_connect(mysql_url)
    except Exception as exc:
        raise CliError("E_LEGACY", "cannot connect to legacy MySQL: %s" % exc, 5)
    processed = 0
    total_txns = 0
    total_batches = 0
    total_matched = 0
    total_exceptions = 0
    try:
        with lconn.cursor() as lcur:
            for day in _day_list(start, end):
                if days_done and watermark and day <= watermark:
                    continue
                day_txns = day_batches = day_matched = day_exceptions = 0
                for channel in cfg["channels"]:
                    lcur.execute(
                        "SELECT channel_ref, channel, business_date, currency, direction, leg_no, leg_count, "
                        "amount_minor, fee_minor, merchant_id, effective_date, effective_time, batch_ref, acquirer_ref "
                        "FROM v1_txn WHERE channel=%s AND business_date=%s", (channel, day))
                    txns = lcur.fetchall()
                    lcur.execute(
                        "SELECT batch_ref, channel, business_date, currency, expected_count, expected_net_minor, source "
                        "FROM v1_batch WHERE channel=%s AND business_date=%s", (channel, day))
                    batches = lcur.fetchall()
                    if not txns and not batches:
                        continue
                    token = ("backfill:%s:%s" % (channel, day.isoformat())).encode()
                    digest = hashlib.sha256(token).hexdigest()
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO inbox_files (digest, file_name, channel, business_date, row_count, status) "
                            "VALUES (%s,%s,%s,%s,%s,'INGESTED') ON CONFLICT (digest) DO NOTHING RETURNING file_id",
                            (digest, "backfill/%s/%s" % (channel, day.isoformat()), channel, day, len(txns)),
                        )
                        got = cur.fetchone()
                        if got is None:
                            cur.execute("SELECT file_id FROM inbox_files WHERE digest=%s", (digest,))
                            file_id = cur.fetchone()[0]
                        else:
                            file_id = got[0]
                    if txns:
                        rows = [(
                            file_id, r[1], r[0], r[2], r[3], r[7], r[8], r[4], r[5], r[6],
                            r[10], r[11], r[12], "{}",
                        ) for r in txns]
                        psycopg2.extras.execute_values(
                            conn.cursor(),
                            "INSERT INTO inbox_txns (file_id, channel, channel_ref, business_date, currency, amount_minor, "
                            "fee_minor, direction, leg_no, leg_count, effective_date, effective_time, batch_ref, raw) "
                            "VALUES %s ON CONFLICT (file_id, channel_ref, leg_no) DO NOTHING",
                            rows, page_size=2000,
                        )
                        day_txns += len(txns)
                    if batches:
                        psycopg2.extras.execute_values(
                            conn.cursor(),
                            "INSERT INTO batches (batch_ref, channel, business_date, currency, expected_count, "
                            "expected_net_minor, status) VALUES %s "
                            "ON CONFLICT (channel, business_date, batch_ref) DO NOTHING",
                            [(b[0], b[1], b[2], b[3], b[4], b[5], "OPEN") for b in batches],
                            page_size=1000,
                        )
                        day_batches += len(batches)
                    stats = run_match(conn, cfg, day, channel)
                    day_matched += stats["matched"]
                    day_exceptions += stats["exceptions"]
                conn.commit()
                processed += 1
                total_txns += day_txns
                total_batches += day_batches
                total_matched += day_matched
                total_exceptions += day_exceptions
                days_done += 1
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO backfill_days (run_id, business_date, transactions, batches, matched, "
                                "exceptions, status) VALUES (%s,%s,%s,%s,%s,%s,'DONE') "
                                "ON CONFLICT (run_id, business_date) DO UPDATE SET transactions=EXCLUDED.transactions, "
                                "batches=EXCLUDED.batches, matched=EXCLUDED.matched, exceptions=EXCLUDED.exceptions",
                                (run_id, day, day_txns, day_batches, day_matched, day_exceptions))
                    cur.execute("UPDATE backfill_runs SET watermark=%s, days_done=%s, updated_at=now() WHERE run_id=%s",
                                (day, days_done, run_id))
                conn.commit()
                fault = int(os.environ.get("TESSERA_FAULT_AFTER_DAYS", "0") or 0)
                if fault > 0 and processed >= fault:
                    os._exit(137)
    finally:
        lconn.close()
    with conn.cursor() as cur:
        cur.execute("UPDATE backfill_runs SET status='DONE', updated_at=now() WHERE run_id=%s", (run_id,))
        cur.execute("SELECT watermark FROM backfill_runs WHERE run_id=%s", (run_id,))
        watermark = cur.fetchone()[0]
    conn.commit()
    return {
        "kind": "BACKFILL", "runId": run_id, "status": "DONE", "daysDone": days_done,
        "daysProcessed": processed, "transactions": total_txns, "batches": total_batches,
        "matched": total_matched, "exceptions": total_exceptions,
        "watermark": watermark.isoformat() if watermark else None, "alreadyComplete": False,
    }
