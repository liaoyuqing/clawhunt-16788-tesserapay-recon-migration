import pytest

from util import cli, ingest, make_doc, pg


DAY = "2026-09-09"


def _open_case(tmp_path, day, ref, batch):
    doc = make_doc("MASTERCARD", day, "EUR", [
        {"ref": ref, "batch": batch, "legs": [(20000, 300, "SALE")]},
    ], adjust=50)
    ingest(doc, tmp_path, batch + ".json")
    cli("match", "--date", day, "--channel", "MASTERCARD")
    cases = cli("case", "list", "--status", "OPEN", "--channel", "MASTERCARD")["cases"]
    return [c for c in cases if c["chain_id"] == "CH-" + batch][0]["case_id"]


def test_four_eyes_version_and_limit(tmp_path):
    case_id = _open_case(tmp_path, DAY, "C-1", "B-C1")
    out = cli("case", "approve", "--id", str(case_id), "--actor", "matcher", "--version", "1",
              "--adjustment-minor", "50", expect=4)
    assert out["error"]["code"] == "E_FOUR_EYES"
    out = cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "9",
              "--adjustment-minor", "50", expect=4)
    assert out["error"]["code"] == "E_CASE_CONFLICT"
    out = cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "1",
              "--adjustment-minor", "5000001", expect=4)
    assert out["error"]["code"] == "E_ADJUST_LIMIT"
    approved = cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "1",
                   "--adjustment-minor", "50")
    assert approved["case"]["status"] == "APPROVED"
    assert approved["case"]["reviewer"] == "checker1"
    assert approved["case"]["optimistic_version"] == 2


def test_close_and_reopen_chain(tmp_path):
    case_id = _open_case(tmp_path, "2026-09-10", "C-2", "B-C2")
    cli("case", "approve", "--id", str(case_id), "--actor", "checker1", "--version", "1",
        "--adjustment-minor", "50")
    out = cli("case", "close", "--id", str(case_id), "--actor", "checker1", "--version", "1", expect=4)
    assert out["error"]["code"] == "E_CASE_CONFLICT"
    closed = cli("case", "close", "--id", str(case_id), "--actor", "checker1", "--version", "2")
    assert closed["case"]["status"] == "CLOSED"
    reopened = cli("case", "reopen", "--id", str(case_id), "--actor", "checker2", "--version", "3",
                   "--reason", "customer dispute")
    new_case = reopened["case"]
    assert new_case["status"] == "OPEN"
    assert new_case["version"] == 2
    assert new_case["chain_id"].endswith("-R2")
    assert new_case["parent_case_id"] == case_id
    shown = cli("case", "show", "--id", str(case_id))["case"]
    assert [e["type"] for e in shown["events"]][:4] == [
        "CASE_OPENED", "CASE_APPROVED", "CASE_CLOSED", "CASE_REOPENED"]


def test_case_events_are_append_only(tmp_path):
    case_id = _open_case(tmp_path, "2026-09-11", "C-3", "B-C3")
    conn = pg()
    try:
        with conn.cursor() as cur:
            with pytest.raises(Exception) as exc:
                cur.execute("UPDATE case_events SET actor='tamper' WHERE case_id=%s", (case_id,))
            assert "append-only" in str(exc.value)
        conn.rollback()
        with pytest.raises(Exception):
            with conn.cursor() as cur:
                cur.execute("DELETE FROM case_events WHERE case_id=%s", (case_id,))
        conn.rollback()
    finally:
        conn.close()


def test_unknown_case_is_a_contract_error(tmp_path):
    # The brief requires a contract error with exit 4 but does not prescribe the
    # mnemonic for an unknown case. Accept any E_* code, not only the reference's.
    out = cli("case", "show", "--id", "999999", expect=4)
    assert isinstance(out["error"]["code"], str) and out["error"]["code"].startswith("E_")
