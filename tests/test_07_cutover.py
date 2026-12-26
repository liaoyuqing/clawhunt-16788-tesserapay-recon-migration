import json
from datetime import date

from util import cli, pg


CLEAN_DAYS = ["2026-09-10", "2026-09-11", "2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17",
              "2026-09-18", "2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24", "2026-09-28",
              "2026-09-29", "2026-09-30"]


def _seed_shadow():
    conn = pg()
    try:
        with conn.cursor() as cur:
            for day in CLEAN_DAYS:
                cur.execute(
                    "INSERT INTO shadow_days (business_date, channel, currency, v1_refs, v3_refs, "
                    "v1_net_minor, v3_net_minor, diff_minor) VALUES (%s,'GCASH','CNY',10,10,1000,1000,0) "
                    "ON CONFLICT (business_date, channel, currency) DO UPDATE SET diff_minor=0",
                    (date.fromisoformat(day),))
        conn.commit()
    finally:
        conn.close()


def test_live_requires_clean_streak():
    out = cli("cutover", "live", "--channel", "GRABPAY", "--date", "2026-09-30", expect=4)
    assert out["error"]["code"] == "E_SHADOW_STREAK"
    out = cli("cutover", "rollback", "--channel", "GRABPAY", "--reason", "premature", expect=4)
    assert out["error"]["code"] == "E_CUTOVER_STATE"


def _as_list(channels):
    """The brief says status returns every channel with its latest event but
    does not prescribe a map versus a list. Normalise both documented readings."""
    if isinstance(channels, dict):
        return [{"channel": ch, "event": v["event"] if isinstance(v, dict) else v}
                for ch, v in channels.items()]
    return channels


def _json_obj(value):
    return json.loads(value) if isinstance(value, str) else value


def test_stage_live_rollback_with_receipt():
    _seed_shadow()
    staged = cli("cutover", "stage", "--channel", "GCASH", "--date", "2026-09-30")
    assert staged["event"] == "CHANNEL_SHADOW"
    live = cli("cutover", "live", "--channel", "GCASH", "--date", "2026-09-30")
    assert live["event"] == "CHANNEL_LIVE"
    # The contract specifies the stored CHANNEL_LIVE payload; a top-level echo is
    # optional and therefore not the thing under test.
    conn = pg()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT payload FROM cutover_events WHERE channel='GCASH' AND event='CHANNEL_LIVE' "
                        "ORDER BY event_id DESC LIMIT 1")
            payload = _json_obj(cur.fetchone()[0])
            assert payload["cleanStreak"] == 14
            assert payload["required"] == 14
    finally:
        conn.close()
    status = _as_list(cli("cutover", "status")["channels"])
    assert [c for c in status if c["channel"] == "GCASH"][0]["event"] == "CHANNEL_LIVE"
    rolled = cli("cutover", "rollback", "--channel", "GCASH", "--reason", "acquirer incident")
    assert rolled["event"] == "CHANNEL_ROLLBACK"
    again = cli("cutover", "rollback", "--channel", "GCASH", "--reason", "again", expect=4)
    assert again["error"]["code"] == "E_CUTOVER_STATE"
    conn = pg()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT receipt FROM rollback_receipts WHERE channel='GCASH'")
            rows = cur.fetchall()
        assert len(rows) == 1
        receipt = _json_obj(rows[0][0])
        assert receipt["mode"] == "legacy-authoritative"
        assert receipt["channel"] == "GCASH"
        assert receipt["reason"] == "acquirer incident"
        # The brief names the counts semantically but not their JSON key casing.
        ledger_counts = [v for k, v in receipt.items() if "ledger" in k.lower()]
        outbox_counts = [v for k, v in receipt.items() if "outbox" in k.lower()]
        assert ledger_counts and outbox_counts
        assert all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in ledger_counts + outbox_counts)
    finally:
        conn.close()
