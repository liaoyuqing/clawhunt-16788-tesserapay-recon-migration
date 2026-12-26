import json

from util import cli, ingest, make_doc, pg, scalar


def test_valid_ingest_and_duplicate(tmp_path):
    doc = make_doc("ALIPAY", "2026-08-10", "CNY", [
        {"ref": "T-1001", "batch": "B-T1", "legs": [(10000, 100, "SALE"), (5000, 50, "SALE")]},
    ])
    first = ingest(doc, tmp_path, "a.json")
    assert first["duplicate"] is False
    assert first["transactions"] == 2
    assert first["batches"] == 1
    again = ingest(doc, tmp_path, "b.json")
    assert again["duplicate"] is True
    assert again["fileId"] == first["fileId"]
    conn = pg()
    try:
        assert scalar(conn, "SELECT count(*) FROM inbox_files WHERE channel='ALIPAY' AND business_date='2026-08-10'") == 1
    finally:
        conn.close()


def test_digest_is_canonical_over_key_order(tmp_path):
    doc = make_doc("ALIPAY", "2026-08-10", "CNY", [
        {"ref": "T-1002", "batch": "B-T2", "legs": [(7777, 77, "SALE")]},
    ])
    reversed_doc = {k: doc[k] for k in reversed(list(doc.keys()))}
    first = ingest(doc, tmp_path, "c.json")
    second = ingest(reversed_doc, tmp_path, "d.json")
    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["digest"] == first["digest"]


def test_zero_decimal_currency_round_trip(tmp_path):
    doc = make_doc("JCB", "2026-08-11", "JPY", [
        {"ref": "J-1", "batch": "B-J1", "legs": [(500, 3, "SALE")]},
    ])
    result = ingest(doc, tmp_path, "jpy.json")
    assert result["duplicate"] is False
    conn = pg()
    try:
        assert scalar(conn, "SELECT amount_minor FROM inbox_txns WHERE channel_ref='J-1'") == 500
        assert scalar(conn, "SELECT expected_net_minor FROM batches WHERE batch_ref='B-J1'") == 497
    finally:
        conn.close()


def test_float_rounding_regression(tmp_path):
    # 0.29 cannot be represented exactly as a binary float; parsing must stay integral.
    doc = make_doc("UNIONPAY", "2026-08-21", "CNY", [
        {"ref": "F-1", "batch": "B-F1", "legs": [(29, 0, "SALE")]},
    ])
    result = ingest(doc, tmp_path, "float.json")
    assert result["duplicate"] is False
    conn = pg()
    try:
        assert scalar(conn, "SELECT amount_minor FROM inbox_txns WHERE channel_ref='F-1'") == 29
        assert scalar(conn, "SELECT expected_net_minor FROM batches WHERE batch_ref='B-F1'") == 29
    finally:
        conn.close()


def test_rejects_fraction_for_zero_decimal_currency(tmp_path):
    doc = make_doc("JCB", "2026-08-11", "JPY", [
        {"ref": "J-2", "batch": "B-J2", "legs": [(500, 0, "SALE")]},
    ])
    doc["transactions"][0]["amount"] = "500.5"
    out = cli("ingest", "--file", _write(tmp_path, "bad-jpy.json", doc), expect=3)
    assert out["error"]["code"] == "E_INBOX"


def test_rejects_imprecise_or_unsafe_decimals(tmp_path):
    for bad in ("1.234", "01.00", "1e3", 100.0, " 1.00"):
        doc = make_doc("ALIPAY", "2026-08-12", "CNY", [
            {"ref": "X-1", "batch": "B-X1", "legs": [(100, 0, "SALE")]},
        ])
        doc["transactions"][0]["amount"] = bad
        out = cli("ingest", "--file", _write(tmp_path, "bad.json", doc), expect=3)
        assert out["error"]["code"] == "E_INBOX"


def test_rejects_unknown_schema_and_leg_gaps(tmp_path):
    doc = make_doc("ALIPAY", "2026-08-12", "CNY", [
        {"ref": "X-2", "batch": "B-X2", "legs": [(100, 0, "SALE")]},
    ])
    doc["schema"] = "tessera.inbox.v2"
    out = cli("ingest", "--file", _write(tmp_path, "schema.json", doc), expect=3)
    assert out["error"]["code"] == "E_INBOX"

    doc = make_doc("ALIPAY", "2026-08-12", "CNY", [
        {"ref": "X-3", "batch": "B-X3", "legs": [(100, 0, "SALE", 2, 2)]},
    ])
    out = cli("ingest", "--file", _write(tmp_path, "legs.json", doc), expect=3)
    assert out["error"]["code"] == "E_INBOX"


def test_rejects_foreign_batch_reference(tmp_path):
    doc = make_doc("ALIPAY", "2026-08-12", "CNY", [
        {"ref": "X-4", "batch": "B-X4", "legs": [(100, 0, "SALE")]},
    ])
    doc["transactions"][0]["batchRef"] = "B-MISSING"
    out = cli("ingest", "--file", _write(tmp_path, "ref.json", doc), expect=3)
    assert out["error"]["code"] == "E_INBOX"


def _write(tmp_path, name, doc):
    path = tmp_path / name
    path.write_text(json.dumps(doc), encoding="utf-8")
    return str(path)
