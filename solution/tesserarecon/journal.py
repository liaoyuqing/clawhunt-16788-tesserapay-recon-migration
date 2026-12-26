import json
import os

from .errors import CliError


def _case(conn, case_id):
    with conn.cursor() as cur:
        cur.execute("SELECT case_id, status, adjust_minor, currency, channel, business_date, optimistic_version "
                    "FROM cases WHERE case_id=%s", (case_id,))
        row = cur.fetchone()
    if row is None:
        raise CliError("E_CASE", "case %s not found" % case_id, 4)
    return row


def post(conn, case_id, idempotency_key, actor, cfg):
    if not idempotency_key or len(idempotency_key) > 120:
        raise CliError("E_KEY", "idempotency key must be 1..120 characters", 2)
    case = _case(conn, case_id)
    if case[1] != "APPROVED":
        raise CliError("E_CASE_STATE", "journal entries require an APPROVED case", 4)
    amount = int(case[2])
    if amount == 0:
        raise CliError("E_NO_ADJUSTMENT", "approved adjustment is zero", 4)
    currency = case[3]
    accounts = cfg.get("settlement", {})
    receivable = accounts.get("receivableAccount", "MERCHANT-RECEIVABLE")
    settlement = accounts.get("batchAccount", "ACQ-SETTLE")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO journal_posts (idempotency_key, case_id, currency, amount_minor) "
            "VALUES (%s,%s,%s,%s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING post_id",
            (idempotency_key, case_id, currency, amount),
        )
        row = cur.fetchone()
    if row is None:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT post_id, case_id, currency, amount_minor, posted_at FROM journal_posts "
                        "WHERE idempotency_key=%s", (idempotency_key,))
            post_id, cid, curr, amt, posted_at = cur.fetchone()
            cur.execute("SELECT account, debit_minor, credit_minor FROM journal_lines WHERE post_id=%s "
                        "ORDER BY line_id", (post_id,))
            lines = [{"account": r[0], "debitMinor": r[1], "creditMinor": r[2]} for r in cur.fetchall()]
        return {
            "kind": "JOURNAL", "postId": post_id, "idempotencyKey": idempotency_key,
            "duplicate": True, "caseId": cid, "currency": curr, "amountMinor": amt,
            "postedAt": posted_at.isoformat(), "lines": lines,
        }
    post_id = row[0]
    magnitude = abs(amount)
    if amount > 0:
        debit, credit = receivable, settlement
    else:
        debit, credit = settlement, receivable
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO journal_lines (post_id, account, debit_minor, credit_minor, currency) "
            "VALUES (%s,%s,%s,0,%s), (%s,%s,0,%s,%s)",
            (post_id, debit, magnitude, currency, post_id, credit, magnitude, currency),
        )
        payload = {
            "postId": post_id, "caseId": case_id, "channel": case[4],
            "businessDate": case[5].isoformat(), "currency": currency,
            "amountMinor": amount, "debit": debit, "credit": credit, "actor": actor,
        }
        cur.execute(
            "INSERT INTO outbox (dedupe_key, aggregate, event, payload) VALUES (%s,'journal','JOURNAL_POSTED',%s::jsonb) "
            "ON CONFLICT (dedupe_key) DO NOTHING",
            ("OUTBOX-" + idempotency_key, json.dumps(payload, sort_keys=True)),
        )
    conn.commit()
    fault = int(os.environ.get("TESSERA_FAULT_AFTER_POST", "0") or 0)
    if fault > 0:
        # Deterministic crash hook: the posting is durable, the caller never sees the reply.
        with open(os.environ.get("TESSERA_FAULT_MARKER", "/tmp/tessera-post-fault"), "a", encoding="utf-8") as fh:
            fh.write("%s\n" % idempotency_key)
        if len(open(os.environ.get("TESSERA_FAULT_MARKER", "/tmp/tessera-post-fault"), encoding="utf-8").readlines()) >= fault:
            os._exit(137)
    return {
        "kind": "JOURNAL", "postId": post_id, "idempotencyKey": idempotency_key,
        "duplicate": False, "caseId": case_id, "currency": currency, "amountMinor": amount,
        "lines": [
            {"account": debit, "debitMinor": magnitude, "creditMinor": 0},
            {"account": credit, "debitMinor": 0, "creditMinor": magnitude},
        ],
    }
