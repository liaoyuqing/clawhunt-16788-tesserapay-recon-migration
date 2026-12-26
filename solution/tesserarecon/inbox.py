import hashlib
import json
import os
from datetime import date

from .errors import CliError
from .money import parse_minor, parse_signed_minor


def canonical_digest(doc):
    payload = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _bad(message):
    raise CliError("E_INBOX", message, 3)


def _date(value, field):
    if not isinstance(value, str):
        _bad("%s must be an ISO date" % field)
    try:
        return date.fromisoformat(value)
    except ValueError:
        _bad("%s is not a real date: %r" % (field, value))


def _time(value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        _bad("effectiveTime must be HH:MM")
    hh, mm = value[:2], value[3:]
    if not (hh.isdigit() and mm.isdigit() and 0 <= int(hh) <= 23 and 0 <= int(mm) <= 59):
        _bad("effectiveTime must be HH:MM")
    return value


def validate_document(doc, cfg):
    if not isinstance(doc, dict) or doc.get("schema") != "tessera.inbox.v3":
        _bad("document schema must be tessera.inbox.v3")
    channel = doc.get("channel")
    if channel not in cfg["_channel_set"]:
        _bad("unknown channel %r" % (channel,))
    business_date = _date(doc.get("businessDate"), "businessDate")
    txns = doc.get("transactions")
    batches = doc.get("batches")
    if not isinstance(txns, list) or not isinstance(batches, list):
        _bad("transactions and batches must be lists")
    if not txns:
        _bad("a file must contain at least one transaction")
    exponents = cfg["_exponents"]
    parsed_batches = {}
    for b in batches:
        if not isinstance(b, dict):
            _bad("batch must be an object")
        ref = b.get("batchRef")
        if not isinstance(ref, str) or not ref:
            _bad("batchRef is required")
        if ref in parsed_batches:
            _bad("duplicate batchRef %s" % ref)
        if b.get("channel") != channel or b.get("businessDate") != business_date.isoformat():
            _bad("batch %s does not belong to this channel/date" % ref)
        currency = b.get("currency")
        if currency not in exponents:
            _bad("batch %s has unknown currency" % ref)
        count = b.get("expectedCount")
        if count is not None and (not isinstance(count, int) or count < 0):
            _bad("batch %s expectedCount must be a non-negative integer" % ref)
        try:
            expected = parse_signed_minor(b.get("expectedNet"), exponents[currency])
        except ValueError as exc:
            _bad("batch %s expectedNet: %s" % (ref, exc))
        parsed_batches[ref] = {
            "batch_ref": ref,
            "currency": currency,
            "expected_count": count,
            "expected_net": expected,
        }
    parsed = []
    groups = {}
    for t in txns:
        if not isinstance(t, dict):
            _bad("transaction must be an object")
        ref = t.get("channelRef")
        if not isinstance(ref, str) or not ref:
            _bad("channelRef is required")
        if t.get("channel") != channel:
            _bad("transaction %s has a foreign channel" % ref)
        if t.get("businessDate") != business_date.isoformat():
            _bad("transaction %s has a foreign businessDate" % ref)
        currency = t.get("currency")
        if currency not in exponents:
            _bad("transaction %s has unknown currency" % ref)
        direction = t.get("direction")
        if direction not in ("SALE", "REFUND"):
            _bad("transaction %s direction must be SALE or REFUND" % ref)
        leg_no = t.get("legNo")
        leg_count = t.get("legCount")
        if not isinstance(leg_no, int) or not isinstance(leg_count, int) or not (1 <= leg_no <= leg_count <= 4):
            _bad("transaction %s has invalid leg numbering" % ref)
        try:
            amount = parse_minor(t.get("amount"), exponents[currency])
            fee = parse_minor(t.get("fee", "0"), exponents[currency])
        except ValueError as exc:
            _bad("transaction %s amount/fee: %s" % (ref, exc))
        if amount <= 0:
            _bad("transaction %s amount must be positive" % ref)
        effective = _date(t.get("effectiveDate"), "effectiveDate")
        effective_time = _time(t.get("effectiveTime"))
        batch_ref = t.get("batchRef")
        if batch_ref is not None and batch_ref not in parsed_batches:
            _bad("transaction %s references unknown batch %r" % (ref, batch_ref))
        row = {
            "channel_ref": ref,
            "currency": currency,
            "direction": direction,
            "leg_no": leg_no,
            "leg_count": leg_count,
            "amount": amount,
            "fee": fee,
            "effective_date": effective,
            "effective_time": effective_time,
            "batch_ref": batch_ref,
            "raw": t,
        }
        parsed.append(row)
        groups.setdefault(ref, []).append(row)
    for ref, legs in groups.items():
        leg_count = legs[0]["leg_count"]
        if sorted(x["leg_no"] for x in legs) != list(range(1, leg_count + 1)):
            _bad("channelRef %s does not carry legs 1..%d exactly once" % (ref, leg_count))
        if len({x["currency"] for x in legs}) != 1 or len({x["direction"] for x in legs}) != 1:
            _bad("channelRef %s mixes currencies or directions" % ref)
        if len({x["batch_ref"] for x in legs}) != 1:
            _bad("channelRef %s spans multiple batches" % ref)
    return {
        "channel": channel,
        "business_date": business_date,
        "transactions": parsed,
        "batches": list(parsed_batches.values()),
        "digest": canonical_digest(doc),
        "name": doc.get("fileName") or None,
    }


def ingest_path(conn, cfg, path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except OSError as exc:
        _bad("cannot read %s: %s" % (path, exc))
    except ValueError as exc:
        _bad("invalid JSON in %s: %s" % (path, exc))
    return ingest(conn, doc, cfg, os.path.basename(path))


def ingest(conn, doc, cfg, file_name=None):
    data = validate_document(doc, cfg)
    name = file_name or data["name"] or "stdin"
    with conn.cursor() as cur:
        cur.execute("SELECT file_id FROM inbox_files WHERE digest = %s", (data["digest"],))
        found = cur.fetchone()
        if found:
            conn.rollback()
            return {
                "fileId": found[0],
                "digest": data["digest"],
                "transactions": 0,
                "batches": 0,
                "duplicate": True,
            }
        cur.execute(
            "INSERT INTO inbox_files (digest, file_name, channel, business_date, row_count, status) "
            "VALUES (%s, %s, %s, %s, %s, 'INGESTED') RETURNING file_id",
            (data["digest"], name, data["channel"], data["business_date"], len(data["transactions"])),
        )
        file_id = cur.fetchone()[0]
    for b in data["batches"]:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO batches (batch_ref, channel, business_date, currency, expected_count, expected_net_minor) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (channel, business_date, batch_ref) DO NOTHING",
                (b["batch_ref"], data["channel"], data["business_date"], b["currency"], b["expected_count"], b["expected_net"]),
            )
    rows = []
    for t in data["transactions"]:
        rows.append((
            file_id, data["channel"], t["channel_ref"], data["business_date"], t["currency"],
            t["amount"], t["fee"], t["direction"], t["leg_no"], t["leg_count"],
            t["effective_date"], t["effective_time"], t["batch_ref"],
            json.dumps(t["raw"], sort_keys=True),
        ))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO inbox_txns (file_id, channel, channel_ref, business_date, currency, amount_minor, "
            "fee_minor, direction, leg_no, leg_count, effective_date, effective_time, batch_ref, raw) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            rows,
        )
    conn.commit()
    return {
        "fileId": file_id,
        "digest": data["digest"],
        "transactions": len(data["transactions"]),
        "batches": len(data["batches"]),
        "duplicate": False,
    }
