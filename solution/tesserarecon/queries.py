def summary(conn):
    with conn.cursor() as cur:
        def one(sql):
            cur.execute(sql)
            return cur.fetchone()[0]
        out = {
            "files": one("SELECT count(*) FROM inbox_files"),
            "transactions": one("SELECT count(*) FROM inbox_txns"),
            "batches": one("SELECT count(*) FROM batches"),
            "matches": one("SELECT count(*) FROM matches"),
            "cases": one("SELECT count(*) FROM cases"),
            "journalPosts": one("SELECT count(*) FROM journal_posts"),
            "outboxPending": one("SELECT count(*) FROM outbox WHERE status='PENDING'"),
            "outboxSent": one("SELECT count(*) FROM outbox WHERE status='SENT'"),
        }
        cur.execute("SELECT status, count(*) FROM matches GROUP BY status ORDER BY status")
        out["matchStatus"] = {k: v for k, v in cur.fetchall()}
        cur.execute("SELECT status, count(*) FROM cases GROUP BY status ORDER BY status")
        out["caseStatus"] = {k: v for k, v in cur.fetchall()}
    return {"kind": "SUMMARY", **out}


def recon(conn, business_date):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT channel, currency, count(*) AS batches, "
            "count(*) FILTER (WHERE status='MATCHED') AS matched, "
            "count(*) FILTER (WHERE status<>'MATCHED') AS exceptions, "
            "coalesce(sum(net_minor) FILTER (WHERE status='MATCHED'),0) AS matched_net "
            "FROM matches WHERE business_date=%s GROUP BY channel, currency ORDER BY channel, currency",
            (business_date,))
        rows = [{"channel": r[0], "currency": r[1], "batches": r[2], "matched": r[3],
                 "exceptions": r[4], "matchedNetMinor": int(r[5])} for r in cur.fetchall()]
    return {"kind": "RECON", "businessDate": business_date.isoformat(), "rows": rows}


def cases(conn, status=None):
    sql = ("SELECT case_id, chain_id, version, status, channel, business_date, currency, adjust_minor, maker, checker "
           "FROM cases")
    params = []
    if status:
        sql += " WHERE status=%s"
        params.append(status)
    sql += " ORDER BY case_id"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = [{"caseId": r[0], "chainId": r[1], "version": r[2], "status": r[3], "channel": r[4],
                 "businessDate": r[5].isoformat(), "currency": r[6], "adjustMinor": r[7],
                 "maker": r[8], "checker": r[9]} for r in cur.fetchall()]
    return {"kind": "CASES", "cases": rows}


def journal(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT post_id, idempotency_key, case_id, currency, amount_minor, posted_at "
                    "FROM journal_posts ORDER BY post_id")
        rows = [{"postId": r[0], "idempotencyKey": r[1], "caseId": r[2], "currency": r[3],
                 "amountMinor": r[4], "postedAt": r[5].isoformat()} for r in cur.fetchall()]
    return {"kind": "JOURNAL_LIST", "posts": rows}


def outbox(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT outbox_id, dedupe_key, status, attempts, created_at FROM outbox ORDER BY outbox_id")
        rows = [{"outboxId": r[0], "dedupeKey": r[1], "status": r[2], "attempts": r[3],
                 "createdAt": r[4].isoformat()} for r in cur.fetchall()]
    return {"kind": "OUTBOX_LIST", "rows": rows}


def shadow(conn, limit=100):
    with conn.cursor() as cur:
        cur.execute("SELECT business_date, channel, currency, v1_refs, v1_net_minor, v3_refs, v3_net_minor, diff_minor "
                    "FROM shadow_days ORDER BY business_date DESC, channel LIMIT %s", (limit,))
        rows = [{"businessDate": r[0].isoformat(), "channel": r[1], "currency": r[2], "v1Refs": r[3],
                 "v1NetMinor": r[4], "v3Refs": r[5], "v3NetMinor": r[6], "diffMinor": r[7]} for r in cur.fetchall()]
    return {"kind": "SHADOW_LIST", "rows": rows}


def backfill(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT run_id, from_date, to_date, status, watermark, days_done FROM backfill_runs ORDER BY run_id")
        rows = [{"runId": r[0], "fromDate": r[1].isoformat(), "toDate": r[2].isoformat(), "status": r[3],
                 "watermark": r[4].isoformat() if r[4] else None, "daysDone": r[5]} for r in cur.fetchall()]
    return {"kind": "BACKFILL_LIST", "runs": rows}
