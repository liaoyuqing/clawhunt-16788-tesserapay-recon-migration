from util import cli, ingest, make_doc, mysql, pg, scalar


def _posted_case(tmp_path, day, ref, batch, key):
    doc = make_doc("AMEX", day, "USD", [
        {"ref": ref, "batch": batch, "legs": [(10000, 100, "SALE")]},
    ], adjust=1)
    ingest(doc, tmp_path, batch + ".json")
    cli("match", "--date", day, "--channel", "AMEX")
    cases = cli("case", "list", "--status", "OPEN", "--channel", "AMEX")["cases"]
    case_id = [c for c in cases if c["chain_id"] == "CH-" + batch][0]["case_id"]
    cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "1",
        "--adjustment-minor", "-1")
    cli("journal", "post", "--case-id", str(case_id), "--key", key)
    return case_id


def _legacy_counts(key):
    conn = mysql()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM v1_outbox WHERE dedupe_key=%s", ("OUTBOX-" + key,))
            outbox = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*), COALESCE(SUM(debit_minor),0), COALESCE(SUM(credit_minor),0) "
                        "FROM v1_recon_ledger WHERE dedupe_key=%s", ("OUTBOX-" + key,))
            return (outbox,) + cur.fetchone()
    finally:
        conn.close()


def test_dispatch_writes_legacy_once(tmp_path):
    _posted_case(tmp_path, "2026-09-15", "A-1", "B-A1", "K-A1")
    result = cli("outbox", "dispatch")
    assert result["dispatched"] >= 1 and result["duplicates"] == 0 and result["failed"] == 0
    assert _legacy_counts("K-A1") == (1, 2, 1, 1)
    again = cli("outbox", "dispatch")
    assert again["dispatched"] == 0 and again["duplicates"] == 0
    assert _legacy_counts("K-A1") == (1, 2, 1, 1)


def test_redelivery_after_lost_ack_is_idempotent(tmp_path):
    _posted_case(tmp_path, "2026-09-16", "A-2", "B-A2", "K-A2")
    cli("outbox", "dispatch")
    conn = pg()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE outbox SET status='PENDING', sent_at=NULL WHERE dedupe_key='OUTBOX-K-A2'")
        conn.commit()
    finally:
        conn.close()
    result = cli("outbox", "dispatch")
    assert result["dispatched"] == 0 and result["duplicates"] == 1
    assert _legacy_counts("K-A2") == (1, 2, 1, 1)


def test_crash_after_legacy_commit_has_no_double_entry(tmp_path):
    _posted_case(tmp_path, "2026-09-17", "A-3", "B-A3", "K-A3")
    marker = tmp_path / "outbox-fault"
    cli("outbox", "dispatch", expect=137,
        env={"TESSERA_FAULT_AFTER_OUTBOX": "1", "TESSERA_FAULT_MARKER": str(marker)})
    assert marker.exists()
    assert _legacy_counts("K-A3") == (1, 2, 1, 1)
    first = cli("outbox", "dispatch")
    assert first["dispatched"] == 0
    assert _legacy_counts("K-A3") == (1, 2, 1, 1)
