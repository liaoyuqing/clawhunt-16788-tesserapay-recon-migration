from util import cli, ingest, make_doc, pg, scalar


def _run(tmp_path, channel, day, refs, **kw):
    doc = make_doc(channel, day, "USD", refs, **kw)
    ingest(doc, tmp_path, day + ".json")
    return cli("match", "--date", day, "--channel", channel)


def _match(day, batch_ref):
    conn = pg()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT status, rule, net_minor, ref_count, candidate_count FROM matches "
                        "WHERE business_date=%s AND batch_ref=%s", (day, batch_ref))
            return cur.fetchone()
    finally:
        conn.close()


def test_direct_reference_match(tmp_path):
    result = _run(tmp_path, "VISA", "2026-09-01", [
        {"ref": "V-1", "batch": "B-V1", "legs": [(10000, 100, "SALE")]},
    ])
    assert result["matched"] == 1 and result["exceptions"] == 0
    assert _match("2026-09-01", "B-V1")[:2] == ("MATCHED", "DIRECT_REF")


def test_short_and_over_are_distinct(tmp_path):
    _run(tmp_path, "VISA", "2026-09-02", [
        {"ref": "V-2", "batch": "B-V2", "legs": [(10000, 100, "SALE")]},
    ], adjust=1)
    assert _match("2026-09-02", "B-V2")[0] == "SHORT"

    _run(tmp_path, "VISA", "2026-09-03", [
        {"ref": "V-3", "batch": "B-V3", "legs": [(10000, 100, "SALE")]},
    ], adjust=-1)
    assert _match("2026-09-03", "B-V3")[0] == "OVER"


def test_count_mismatch_is_ambiguous_not_matched(tmp_path):
    _run(tmp_path, "VISA", "2026-09-04", [
        {"ref": "V-4", "batch": "B-V4", "legs": [(10000, 100, "SALE")]},
    ], batches=[{"batchRef": "B-V4", "channel": "VISA", "businessDate": "2026-09-04", "currency": "USD",
                 "expectedCount": 2, "expectedNet": "99.00"}])
    status, rule, _, _, _ = _match("2026-09-04", "B-V4")
    assert status == "AMBIGUOUS" and rule == "COUNT_MISMATCH"


def test_reconstructs_unique_net_without_batch_ref(tmp_path):
    _run(tmp_path, "VISA", "2026-09-05", [
        {"ref": "V-5", "legs": [(10000, 100, "SALE")]},
    ], batches=[{"batchRef": "B-V5", "channel": "VISA", "businessDate": "2026-09-05", "currency": "USD",
                 "expectedCount": 1, "expectedNet": "99.00"}])
    assert _match("2026-09-05", "B-V5")[:2] == ("MATCHED", "NET_UNIQUE")


def test_reconstructs_ambiguous_net(tmp_path):
    _run(tmp_path, "VISA", "2026-09-06", [
        {"ref": "V-6A", "legs": [(10000, 100, "SALE")]},
        {"ref": "V-6B", "legs": [(10000, 100, "SALE")]},
    ], batches=[{"batchRef": "B-V6", "channel": "VISA", "businessDate": "2026-09-06", "currency": "USD",
                 "expectedCount": 1, "expectedNet": "99.00"}])
    status, rule, _, _, candidates = _match("2026-09-06", "B-V6")
    assert status == "AMBIGUOUS" and rule == "NET_AMBIGUOUS" and candidates == 2


def test_refund_uses_negative_signed_net(tmp_path):
    _run(tmp_path, "VISA", "2026-09-07", [
        {"ref": "V-7", "batch": "B-V7", "legs": [(10000, 100, "REFUND")]},
    ])
    status, rule, net, _, _ = _match("2026-09-07", "B-V7")
    assert status == "MATCHED" and rule == "DIRECT_REF" and net == -9900


def test_multi_leg_group_sums_all_legs(tmp_path):
    _run(tmp_path, "VISA", "2026-09-08", [
        {"ref": "V-8", "batch": "B-V8", "legs": [(6000, 60, "SALE", 1, 2), (4000, 40, "SALE", 2, 2)]},
    ])
    assert _match("2026-09-08", "B-V8")[0] == "MATCHED"
    conn = pg()
    try:
        assert scalar(conn, "SELECT leg_count FROM matches WHERE batch_ref='B-V8'") == 2
    finally:
        conn.close()
