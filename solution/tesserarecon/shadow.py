from datetime import date, timedelta

from .errors import CliError
from .legacy import connect as legacy_connect

NET_SQL = ("(CASE WHEN direction='REFUND' THEN -1 ELSE 1 END) * (amount_minor - fee_minor)")


def is_business_day(cfg, d):
    if d.weekday() >= 5:
        return False
    return d.isoformat() not in set(cfg.get("businessCalendar", {}).get("holidays", []))


def previous_business_day(cfg, d):
    while not is_business_day(cfg, d):
        d -= timedelta(days=1)
    return d


def _v1(conn, start, end, mysql_url):
    lconn = legacy_connect(mysql_url)
    try:
        with lconn.cursor() as cur:
            cur.execute(
                "SELECT business_date, channel, currency, COUNT(DISTINCT channel_ref), SUM(%s) "
                "FROM v1_txn WHERE business_date BETWEEN %%s AND %%s GROUP BY business_date, channel, currency" % NET_SQL,
                (start, end))
            out = {}
            for d, ch, curr, refs, net in cur.fetchall():
                out[(d, ch, curr)] = (refs, int(net or 0))
            return out
    finally:
        lconn.close()


def _v3(conn, start, end):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT business_date, channel, currency, COUNT(DISTINCT channel_ref), SUM(%s) "
            "FROM inbox_txns WHERE business_date BETWEEN %%s AND %%s GROUP BY business_date, channel, currency" % NET_SQL,
            (start, end))
        return {(d, ch, curr): (refs, int(net or 0)) for d, ch, curr, refs, net in cur.fetchall()}


def clean_streak(conn, cfg, channel, as_of):
    with conn.cursor() as cur:
        cur.execute("SELECT business_date, SUM(ABS(diff_minor)) FROM shadow_days WHERE channel=%s AND business_date<=%s "
                    "GROUP BY business_date", (channel, as_of))
        rows = {d: abs(int(total)) for d, total in cur.fetchall()}
    if not rows:
        return 0
    d = as_of
    while d not in rows:
        d -= timedelta(days=1)
    streak = 0
    while True:
        if d not in rows:
            break
        if rows[d] != 0:
            break
        streak += 1
        nxt = previous_business_day(cfg, d - timedelta(days=1))
        if nxt == d:
            break
        d = nxt
    return streak


def run(conn, cfg, start, end, mysql_url=None):
    if start > end:
        raise CliError("E_RANGE", "--from must not be after --to", 2)
    v1 = _v1(conn, start, end, mysql_url)
    v3 = _v3(conn, start, end)
    keys = sorted(set(v1) | set(v3))
    rows = 0
    zero = 0
    for d, ch, curr in keys:
        r1, n1 = v1.get((d, ch, curr), (0, 0))
        r3, n3 = v3.get((d, ch, curr), (0, 0))
        diff = n3 - n1
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO shadow_days (business_date, channel, currency, v1_refs, v1_net_minor, v3_refs, "
                "v3_net_minor, diff_minor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (business_date, channel, currency) DO UPDATE SET v1_refs=EXCLUDED.v1_refs, "
                "v1_net_minor=EXCLUDED.v1_net_minor, v3_refs=EXCLUDED.v3_refs, v3_net_minor=EXCLUDED.v3_net_minor, "
                "diff_minor=EXCLUDED.diff_minor",
                (d, ch, curr, r1, n1, r3, n3, diff))
        rows += 1
        if diff == 0:
            zero += 1
    conn.commit()
    streaks = {}
    for ch in cfg["channels"]:
        with conn.cursor() as cur:
            cur.execute("SELECT max(business_date) FROM shadow_days WHERE channel=%s", (ch,))
            last = cur.fetchone()[0]
        streaks[ch] = clean_streak(conn, cfg, ch, last) if last else 0
    return {"kind": "SHADOW", "rows": rows, "zeroDiffRows": zero, "channels": streaks}
