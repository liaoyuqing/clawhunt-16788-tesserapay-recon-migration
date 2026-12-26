from util import cli, pg, scalar


def _counts(start, end):
    conn = pg()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*), count(DISTINCT batch_ref) FROM matches "
                        "WHERE business_date BETWEEN %s AND %s", (start, end))
            return cur.fetchone()
    finally:
        conn.close()


def test_backfill_matches_legacy_and_shadow_is_zero():
    result = cli("backfill", "run", "--from", "2026-08-13", "--to", "2026-08-14")
    assert result["status"] == "DONE"
    assert result["matched"] == result["batches"]
    assert result["exceptions"] == 0
    assert result["transactions"] > 0
    shadow = cli("shadow", "run", "--from", "2026-08-13", "--to", "2026-08-14")
    assert shadow["rows"] > 0
    assert shadow["zeroDiffRows"] == shadow["rows"]


def test_backfill_is_guarded_and_resumable():
    out = cli("backfill", "run", "--from", "2026-08-13", "--to", "2026-08-14", expect=4)
    assert out["error"]["code"] == "E_BACKFILL_STATE"
    done = cli("backfill", "run", "--from", "2026-08-13", "--to", "2026-08-14", "--resume")
    assert done["alreadyComplete"] is True
    assert done["status"] == "DONE"


def test_backfill_crash_resumes_from_watermark():
    marker = "unused"
    cli("backfill", "run", "--from", "2026-08-17", "--to", "2026-08-19", expect=137,
        env={"TESSERA_FAULT_AFTER_DAYS": "1"})
    resumed = cli("backfill", "run", "--from", "2026-08-17", "--to", "2026-08-19", "--resume")
    assert resumed["status"] == "DONE"
    assert resumed["daysDone"] == 3
    assert resumed["watermark"] == "2026-08-19"
    total, distinct = _counts("2026-08-17", "2026-08-19")
    assert total == distinct
    again = cli("backfill", "run", "--from", "2026-08-17", "--to", "2026-08-19", "--resume")
    assert again["alreadyComplete"] is True
    runs = cli("backfill", "list")["runs"]
    # The brief says the runs are snake_case; accept camelCase from the
    # reference as well rather than testing an undocumented key casing.
    matching = [r for r in runs if r.get("from_date", r.get("fromDate")) == "2026-08-17"]
    assert matching
    assert matching[0].get("days_done", matching[0].get("daysDone")) == 3
