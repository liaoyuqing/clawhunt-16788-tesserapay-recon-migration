from collections import OrderedDict

from .errors import CliError


def _signed(t):
    amount = t["amount_minor"]
    fee = t["fee_minor"]
    if t["direction"] == "REFUND":
        return -amount + fee
    return amount - fee


def _groups(txns):
    groups = OrderedDict()
    for t in txns:
        groups.setdefault(t["channel_ref"], []).append(t)
    return groups


def _group_summary(legs):
    net = sum(_signed(t) for t in legs)
    gross = sum(t["amount_minor"] * (-1 if t["direction"] == "REFUND" else 1) for t in legs)
    fee = sum(t["fee_minor"] * (-1 if t["direction"] == "REFUND" else 1) for t in legs)
    return {
        "refs": [legs[0]["channel_ref"]],
        "net": net,
        "gross": gross,
        "fee": fee,
        "legs": len(legs),
        "leg_ids": [t["txn_id"] for t in legs],
    }


def match_batch(conn, batch, cfg):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT txn_id, channel_ref, amount_minor, fee_minor, direction, leg_no, leg_count, batch_ref, status "
            "FROM inbox_txns WHERE channel=%s AND business_date=%s AND currency=%s AND status='OPEN' "
            "ORDER BY channel_ref, leg_no",
            (batch["channel"], batch["business_date"], batch["currency"]),
        )
        cols = [c[0] for c in cur.description]
        txns = [dict(zip(cols, row)) for row in cur.fetchall()]
    if not txns:
        return {
            "status": "SHORT", "rule": "NO_TXNS", "ref_count": 0, "leg_count": 0,
            "gross": 0, "fee": 0, "net": 0, "txn_ids": [], "candidates": [],
        }
    assigned = [t for t in txns if t["batch_ref"] == batch["batch_ref"]]
    expected_net = batch["expected_net_minor"]
    expected_count = batch["expected_count"]
    candidates = []
    if assigned:
        groups = _groups(assigned)
        summaries = [_group_summary(legs) for legs in groups.values()]
        net = sum(s["net"] for s in summaries)
        gross = sum(s["gross"] for s in summaries)
        fee = sum(s["fee"] for s in summaries)
        ref_count = len(summaries)
        leg_count = sum(s["legs"] for s in summaries)
        txn_ids = [tid for s in summaries for tid in s["leg_ids"]]
        count_ok = expected_count is None or expected_count == ref_count
        if net == expected_net and count_ok:
            status, rule = "MATCHED", "DIRECT_REF"
        elif net == expected_net and not count_ok:
            status, rule = "AMBIGUOUS", "COUNT_MISMATCH"
        elif net < expected_net:
            status, rule = "SHORT", "SHORT"
        else:
            status, rule = "OVER", "OVER"
        return {
            "status": status, "rule": rule, "ref_count": ref_count, "leg_count": leg_count,
            "gross": gross, "fee": fee, "net": net, "txn_ids": txn_ids, "candidates": [],
        }
    # No transaction carries this batchRef: reconstruct candidate ref groups by net.
    unassigned = [t for t in txns if t["batch_ref"] is None]
    for legs in _groups(unassigned).values():
        s = _group_summary(legs)
        if s["net"] == expected_net and (expected_count is None or expected_count == 1):
            candidates.append(s)
    if len(candidates) == 1:
        s = candidates[0]
        return {
            "status": "MATCHED", "rule": "NET_UNIQUE", "ref_count": 1, "leg_count": s["legs"],
            "gross": s["gross"], "fee": s["fee"], "net": s["net"], "txn_ids": s["leg_ids"], "candidates": [],
        }
    if len(candidates) > 1:
        return {
            "status": "AMBIGUOUS", "rule": "NET_AMBIGUOUS", "ref_count": len(candidates),
            "leg_count": sum(c["legs"] for c in candidates),
            "gross": sum(c["gross"] for c in candidates), "fee": sum(c["fee"] for c in candidates),
            "net": sum(c["net"] for c in candidates),
            "txn_ids": [tid for c in candidates for tid in c["leg_ids"]],
            "candidates": candidates,
        }
    total = sum(_signed(t) for t in unassigned)
    status = "SHORT" if total < expected_net else "OVER"
    return {
        "status": status, "rule": "NO_CANDIDATE", "ref_count": 0, "leg_count": 0,
        "gross": total, "fee": 0, "net": total, "txn_ids": [], "candidates": [],
    }


def run_match(conn, cfg, business_date, channel=None):
    sql = ("SELECT batch_id, batch_ref, channel, business_date, currency, expected_count, expected_net_minor "
           "FROM batches WHERE business_date=%s AND status='OPEN'")
    params = [business_date]
    if channel:
        sql += " AND channel=%s"
        params.append(channel)
    sql += " ORDER BY channel, currency, batch_ref"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        batches = [dict(zip(cols, row)) for row in cur.fetchall()]
    stats = {"batches": len(batches), "matched": 0, "exceptions": 0, "ambiguous": 0, "casesCreated": 0}
    for batch in batches:
        result = match_batch(conn, batch, cfg)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO matches (batch_id, channel, business_date, currency, batch_ref, ref_count, leg_count, "
                "gross_minor, fee_minor, net_minor, status, rule, candidate_count) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING match_id",
                (batch["batch_id"], batch["channel"], batch["business_date"], batch["currency"], batch["batch_ref"],
                 result["ref_count"], result["leg_count"], result["gross"], result["fee"], result["net"],
                 result["status"], result["rule"], len(result["candidates"])),
            )
            match_id = cur.fetchone()[0]
            for txn_id in result["txn_ids"]:
                cur.execute("INSERT INTO match_legs (match_id, txn_id) VALUES (%s,%s)", (match_id, txn_id))
            for i, cand in enumerate(result["candidates"], 1):
                import json
                cur.execute(
                    "INSERT INTO match_candidates (match_id, candidate_no, refs, leg_count, net_minor) "
                    "VALUES (%s,%s,%s::jsonb,%s,%s)",
                    (match_id, i, json.dumps(cand["refs"]), cand["legs"], cand["net"]),
                )
            status = "MATCHED" if result["status"] == "MATCHED" else "EXCEPTION"
            cur.execute("UPDATE inbox_txns SET status=%s WHERE txn_id = ANY(%s)",
                        (status, result["txn_ids"] or [0]))
            cur.execute("UPDATE batches SET status=%s WHERE batch_id=%s", (status, batch["batch_id"]))
            if result["status"] == "MATCHED":
                stats["matched"] += 1
            else:
                stats["exceptions"] += 1
                if result["status"] == "AMBIGUOUS":
                    stats["ambiguous"] += 1
                chain = "CH-%s" % batch["batch_ref"]
                cur.execute(
                    "INSERT INTO cases (chain_id, version, match_id, channel, business_date, currency, status, "
                    "maker, reason) VALUES (%s, 1, %s, %s, %s, %s, 'OPEN', 'matcher', %s) "
                    "ON CONFLICT (chain_id, version) DO NOTHING RETURNING case_id",
                    (chain, match_id, batch["channel"], batch["business_date"], batch["currency"], result["rule"]),
                )
                row = cur.fetchone()
                if row:
                    stats["casesCreated"] += 1
                    cur.execute(
                        "INSERT INTO case_events (case_id, type, actor, payload) VALUES (%s,'CASE_OPENED','matcher',%s)",
                        (row[0], '{"rule":"%s"}' % result["rule"]),
                    )
    return stats
