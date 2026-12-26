import json

from .errors import CliError

CASE_COLS = ("case_id, chain_id, parent_case_id, version, match_id, channel, business_date, currency, "
             "status, maker, reviewer, adjust_minor, reason, optimistic_version, created_at, closed_at")


def _row(cur):
    cols = [c[0] for c in cur.description]
    row = cur.fetchone()
    if row is None:
        return None
    out = dict(zip(cols, row))
    if "business_date" in out and out["business_date"] is not None:
        out["business_date"] = out["business_date"].isoformat()
    for key in ("created_at", "closed_at", "at"):
        if key in out and out[key] is not None:
            out[key] = out[key].isoformat()
    return out


def get_case(conn, case_id, for_update=False):
    sql = "SELECT %s FROM cases WHERE case_id=%%s" % CASE_COLS
    if for_update:
        sql += " FOR UPDATE"
    with conn.cursor() as cur:
        cur.execute(sql, (case_id,))
        row = _row(cur)
    if row is None:
        raise CliError("E_CASE", "case %s not found" % case_id, 4)
    return row


def _event(conn, case_id, kind, actor, payload=None):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO case_events (case_id, type, actor, payload) VALUES (%s,%s,%s,%s::jsonb)",
                    (case_id, kind, actor, json.dumps(payload or {})))


def approve(conn, case_id, actor, version, adjust_minor, reason, cfg):
    case = get_case(conn, case_id, for_update=True)
    if case["status"] != "OPEN":
        raise CliError("E_CASE_STATE", "case is %s, not OPEN" % case["status"], 4)
    if actor == case["maker"]:
        raise CliError("E_FOUR_EYES", "maker and reviewer must differ", 4)
    if int(version) != case["optimistic_version"]:
        raise CliError("E_CASE_CONFLICT", "stale version %s (current %s)" % (version, case["optimistic_version"]), 4)
    limit = int(cfg.get("limits", {}).get("maxAdjustmentMinor", 5000000))
    if abs(int(adjust_minor)) > limit:
        raise CliError("E_ADJUST_LIMIT", "adjustment exceeds limit", 4)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE cases SET status='APPROVED', reviewer=%s, adjust_minor=%s, reason=%s, "
            "optimistic_version=optimistic_version+1 WHERE case_id=%s",
            (actor, int(adjust_minor), reason, case_id),
        )
    _event(conn, case_id, "CASE_APPROVED", actor, {"adjustMinor": int(adjust_minor), "reason": reason})
    conn.commit()
    return get_case(conn, case_id)


def close(conn, case_id, actor, version):
    case = get_case(conn, case_id, for_update=True)
    if case["status"] != "APPROVED":
        raise CliError("E_CASE_STATE", "only an APPROVED case can be closed", 4)
    if int(version) != case["optimistic_version"]:
        raise CliError("E_CASE_CONFLICT", "stale version %s (current %s)" % (version, case["optimistic_version"]), 4)
    with conn.cursor() as cur:
        cur.execute("UPDATE cases SET status='CLOSED', closed_at=now(), optimistic_version=optimistic_version+1 "
                    "WHERE case_id=%s", (case_id,))
    _event(conn, case_id, "CASE_CLOSED", actor, {})
    conn.commit()
    return get_case(conn, case_id)


def reopen(conn, case_id, actor, version, reason):
    case = get_case(conn, case_id, for_update=True)
    if case["status"] != "CLOSED":
        raise CliError("E_CASE_STATE", "only a CLOSED case can be reopened", 4)
    if int(version) != case["optimistic_version"]:
        raise CliError("E_CASE_CONFLICT", "stale version %s (current %s)" % (version, case["optimistic_version"]), 4)
    new_version = case["version"] + 1
    new_chain = "%s-R%d" % (case["chain_id"], new_version)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO cases (chain_id, parent_case_id, version, match_id, channel, business_date, currency, "
            "status, maker, reason) VALUES (%s,%s,%s,%s,%s,%s,%s,'OPEN',%s,%s) RETURNING case_id",
            (new_chain, case_id, new_version, case["match_id"], case["channel"], case["business_date"],
             case["currency"], actor, reason),
        )
        new_id = cur.fetchone()[0]
    _event(conn, case_id, "CASE_REOPENED", actor, {"newCaseId": new_id, "reason": reason})
    _event(conn, new_id, "CASE_OPENED", actor, {"parentCaseId": case_id, "reason": reason})
    conn.commit()
    return get_case(conn, new_id)


def show(conn, case_id):
    case = get_case(conn, case_id)
    with conn.cursor() as cur:
        cur.execute("SELECT seq, type, actor, at, payload FROM case_events WHERE case_id=%s ORDER BY seq", (case_id,))
        events = []
        for seq, kind, actor, at, payload in cur.fetchall():
            events.append({"seq": seq, "type": kind, "actor": actor, "at": at.isoformat(), "payload": payload})
        cur.execute("SELECT match_id, status, rule, net_minor, ref_count, leg_count, candidate_count FROM matches "
                    "WHERE match_id=%s", (case["match_id"],))
        m = cur.fetchone()
        match = None if m is None else {
            "matchId": m[0], "status": m[1], "rule": m[2], "netMinor": m[3],
            "refCount": m[4], "legCount": m[5], "candidateCount": m[6],
        }
        cur.execute("SELECT candidate_no, refs, leg_count, net_minor FROM match_candidates WHERE match_id=%s "
                    "ORDER BY candidate_no", (case["match_id"],))
        candidates = [{"candidateNo": r[0], "refs": r[1], "legCount": r[2], "netMinor": r[3]} for r in cur.fetchall()]
    case["events"] = events
    case["match"] = match
    case["candidates"] = candidates
    return case


def list_cases(conn, status=None, channel=None):
    sql = "SELECT %s FROM cases" % CASE_COLS
    params = []
    where = []
    if status:
        where.append("status=%s")
        params.append(status)
    if channel:
        where.append("channel=%s")
        params.append(channel)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY case_id"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        items = []
        for row in cur.fetchall():
            d = dict(zip(cols, row))
            d["business_date"] = d["business_date"].isoformat()
            d["created_at"] = d["created_at"].isoformat()
            d["closed_at"] = d["closed_at"].isoformat() if d["closed_at"] else None
            items.append(d)
    return items
