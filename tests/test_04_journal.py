from util import cli, ingest, make_doc, pg, scalar


def _approved_case(tmp_path, day, ref, batch):
    doc = make_doc("JCB", day, "CNY", [
        {"ref": ref, "batch": batch, "legs": [(10000, 100, "SALE")]},
    ], adjust=1)
    ingest(doc, tmp_path, batch + ".json")
    cli("match", "--date", day, "--channel", "JCB")
    cases = cli("case", "list", "--status", "OPEN", "--channel", "JCB")["cases"]
    case_id = [c for c in cases if c["chain_id"] == "CH-" + batch][0]["case_id"]
    cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "1",
        "--adjustment-minor", "-1")
    return case_id


def test_post_is_balanced_and_idempotent(tmp_path):
    case_id = _approved_case(tmp_path, "2026-09-12", "J-10", "B-J10")
    first = cli("journal", "post", "--case-id", str(case_id), "--key", "K-J10")
    assert first["duplicate"] is False
    assert len(first["lines"]) == 2
    debit = sum(line["debitMinor"] for line in first["lines"])
    credit = sum(line["creditMinor"] for line in first["lines"])
    assert debit == credit == 1
    assert {line["account"] for line in first["lines"]} == {"ACQ-SETTLE", "MERCHANT-RECEIVABLE"}

    again = cli("journal", "post", "--case-id", str(case_id), "--key", "K-J10")
    assert again["duplicate"] is True
    assert again["postId"] == first["postId"]
    assert again["lines"] == first["lines"]

    conn = pg()
    try:
        assert scalar(conn, "SELECT count(*) FROM journal_posts WHERE idempotency_key='K-J10'") == 1
        assert scalar(conn, "SELECT count(*) FROM outbox WHERE dedupe_key='OUTBOX-K-J10'") == 1
        total_debit = scalar(conn, "SELECT sum(debit_minor) FROM journal_lines WHERE post_id=%s", (first["postId"],))
        assert total_debit == 1
    finally:
        conn.close()


def test_post_requires_approved_case(tmp_path):
    doc = make_doc("JCB", "2026-09-13", "CNY", [
        {"ref": "J-11", "batch": "B-J11", "legs": [(10000, 100, "SALE")]},
    ], adjust=1)
    ingest(doc, tmp_path, "open.json")
    cli("match", "--date", "2026-09-13", "--channel", "JCB")
    cases = cli("case", "list", "--status", "OPEN", "--channel", "JCB")["cases"]
    case_id = [c for c in cases if c["chain_id"] == "CH-B-J11"][0]["case_id"]
    out = cli("journal", "post", "--case-id", str(case_id), "--key", "K-OPEN", expect=4)
    assert out["error"]["code"] == "E_CASE_STATE"


def test_crash_after_commit_recovers_by_key(tmp_path):
    case_id = _approved_case(tmp_path, "2026-09-14", "J-12", "B-J12")
    marker = tmp_path / "post-fault"
    cli("journal", "post", "--case-id", str(case_id), "--key", "K-J12", expect=137,
        env={"TESSERA_FAULT_AFTER_POST": "1", "TESSERA_FAULT_MARKER": str(marker)})
    assert marker.exists()
    recovered = cli("journal", "post", "--case-id", str(case_id), "--key", "K-J12")
    assert recovered["duplicate"] is True
    conn = pg()
    try:
        assert scalar(conn, "SELECT count(*) FROM journal_posts WHERE idempotency_key='K-J12'") == 1
        assert scalar(conn, "SELECT count(*) FROM journal_lines WHERE post_id=%s", (recovered["postId"],)) == 2
    finally:
        conn.close()
