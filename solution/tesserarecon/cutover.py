import json

from .errors import CliError
from .legacy import connect as legacy_connect
from .shadow import clean_streak


def _latest(conn, channel):
    with conn.cursor() as cur:
        cur.execute("SELECT event, at FROM cutover_events WHERE channel=%s ORDER BY event_id DESC LIMIT 1", (channel,))
        return cur.fetchone()


def stage(conn, channel, as_of):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO cutover_events (channel, event, business_date, actor) VALUES (%s,'CHANNEL_SHADOW',%s,'ops') "
                    "RETURNING event_id", (channel, as_of))
        event_id = cur.fetchone()[0]
    conn.commit()
    return {"kind": "CUTOVER", "event": "CHANNEL_SHADOW", "channel": channel, "eventId": event_id,
            "businessDate": as_of.isoformat()}


def live(conn, cfg, channel, as_of):
    latest = _latest(conn, channel)
    if latest and latest[0] == "CHANNEL_LIVE":
        raise CliError("E_CUTOVER_STATE", "channel %s is already live" % channel, 4)
    minimum = int(cfg["shadow"]["minConsecutiveCleanDays"])
    streak = clean_streak(conn, cfg, channel, as_of)
    if streak < minimum:
        raise CliError("E_SHADOW_STREAK", "clean shadow streak %d < required %d for %s" % (streak, minimum, channel), 4)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO cutover_events (channel, event, business_date, actor, payload) "
                    "VALUES (%s,'CHANNEL_LIVE',%s,'ops',%s::jsonb) RETURNING event_id",
                    (channel, as_of, json.dumps({"cleanStreak": streak, "required": minimum})))
        event_id = cur.fetchone()[0]
    conn.commit()
    return {"kind": "CUTOVER", "event": "CHANNEL_LIVE", "channel": channel, "eventId": event_id,
            "businessDate": as_of.isoformat(), "cleanStreak": streak, "required": minimum}


def rollback(conn, cfg, channel, reason, as_of=None, mysql_url=None):
    latest = _latest(conn, channel)
    if latest is None or latest[0] != "CHANNEL_LIVE":
        raise CliError("E_CUTOVER_STATE", "channel %s has no live cutover to roll back" % channel, 4)
    as_of = as_of or latest[1].date()
    lconn = legacy_connect(mysql_url)
    try:
        with lconn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM v1_recon_ledger WHERE channel=%s", (channel,))
            ledger_rows = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM v1_outbox")
            outbox_rows = cur.fetchone()[0]
    finally:
        lconn.close()
    receipt = {"channel": channel, "reason": reason, "asOf": as_of.isoformat(),
               "legacyReconLedgerRows": ledger_rows, "legacyOutboxRows": outbox_rows,
               "mode": "legacy-authoritative"}
    with conn.cursor() as cur:
        cur.execute("INSERT INTO cutover_events (channel, event, business_date, actor, payload) "
                    "VALUES (%s,'CHANNEL_ROLLBACK',%s,'ops',%s::jsonb) RETURNING event_id",
                    (channel, as_of, json.dumps(receipt)))
        event_id = cur.fetchone()[0]
        cur.execute("INSERT INTO rollback_receipts (channel, cutover_event_id, reason, receipt) "
                    "VALUES (%s,%s,%s,%s::jsonb)", (channel, event_id, reason, json.dumps(receipt)))
    conn.commit()
    return {"kind": "CUTOVER", "event": "CHANNEL_ROLLBACK", "channel": channel, "eventId": event_id,
            "receipt": receipt}


def status(conn, channels):
    out = []
    for ch in channels:
        latest = _latest(conn, ch)
        out.append({"channel": ch, "event": latest[0] if latest else "LEGACY_ONLY",
                    "occurredAt": latest[1].isoformat() if latest else None})
    return {"kind": "CUTOVER_STATUS", "channels": out}
