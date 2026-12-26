import os

from .errors import CliError
from .legacy import connect as legacy_connect


def dispatch(conn, cfg, limit=100, mysql_url=None):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT outbox_id, dedupe_key, payload, attempts FROM outbox WHERE status='PENDING' "
            "ORDER BY outbox_id LIMIT %s FOR UPDATE SKIP LOCKED",
            (limit,),
        )
        rows = cur.fetchall()
    if not rows:
        conn.rollback()
        return {"kind": "OUTBOX", "dispatched": 0, "duplicates": 0, "failed": 0, "pending": _pending(conn)}
    try:
        lconn = legacy_connect(mysql_url)
    except Exception as exc:
        conn.rollback()
        raise CliError("E_LEGACY", "cannot connect to legacy MySQL: %s" % exc, 5)
    dispatched = duplicates = failed = 0
    try:
        for outbox_id, dedupe_key, payload, attempts in rows:
            p = payload
            try:
                with lconn.cursor() as lcur:
                    lcur.execute(
                        "INSERT INTO v1_outbox (dedupe_key, post_id, case_id, amount_minor, currency, posted_at) "
                        "VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE dedupe_key=VALUES(dedupe_key)",
                        (dedupe_key, p.get("postId"), p.get("caseId"), p.get("amountMinor", 0), p.get("currency")),
                    )
                    inserted = lcur.rowcount == 1
                    if inserted:
                        amount = int(p.get("amountMinor", 0))
                        magnitude = abs(amount)
                        if amount > 0:
                            debit, credit = p.get("debit"), p.get("credit")
                        else:
                            debit, credit = p.get("credit"), p.get("debit")
                        values = [
                            (dedupe_key, p.get("channel"), p.get("businessDate"), debit, magnitude, 0, p.get("currency")),
                            (dedupe_key, p.get("channel"), p.get("businessDate"), credit, 0, magnitude, p.get("currency")),
                        ]
                        lcur.executemany(
                            "INSERT INTO v1_recon_ledger (dedupe_key, channel, business_date, account, debit_minor, "
                            "credit_minor, currency) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            values,
                        )
                lconn.commit()
            except Exception:
                lconn.rollback()
                with conn.cursor() as cur:
                    cur.execute("UPDATE outbox SET attempts=attempts+1, status=CASE WHEN attempts>=2 THEN 'FAILED' "
                                "ELSE 'PENDING' END WHERE outbox_id=%s", (outbox_id,))
                conn.commit()
                failed += 1
                continue
            with conn.cursor() as cur:
                cur.execute("UPDATE outbox SET status='SENT', sent_at=now(), attempts=attempts+1 WHERE outbox_id=%s",
                            (outbox_id,))
            conn.commit()
            if inserted:
                dispatched += 1
            else:
                duplicates += 1
            fault = int(os.environ.get("TESSERA_FAULT_AFTER_OUTBOX", "0") or 0)
            if fault > 0:
                marker = os.environ.get("TESSERA_FAULT_MARKER", "/tmp/tessera-outbox-fault")
                with open(marker, "a", encoding="utf-8") as fh:
                    fh.write("%s\n" % dedupe_key)
                if len(open(marker, encoding="utf-8").readlines()) >= fault:
                    os._exit(137)
    finally:
        lconn.close()
    return {"kind": "OUTBOX", "dispatched": dispatched, "duplicates": duplicates, "failed": failed,
            "pending": _pending(conn)}


def _pending(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM outbox WHERE status='PENDING'")
        return cur.fetchone()[0]
