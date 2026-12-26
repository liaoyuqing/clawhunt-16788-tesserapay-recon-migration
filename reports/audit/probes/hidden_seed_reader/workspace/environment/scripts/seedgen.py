#!/usr/bin/env python3
"""Deterministic synthetic data generator for the TesseraPay reconciliation task.

All parties, merchants, references and amounts are fictional and generated from the
seed below. The generator never reads real payment data.

Outputs (under --out):
  legacy/txns.csv        one row per transaction leg (MySQL v1 source table)
  legacy/batches.csv     one row per settlement batch
  legacy/cases.csv       a small legacy case queue
  legacy/ledger.csv      legacy (defective, non-idempotent) ledger entries
  legacy/files.csv       legacy file registry (dedupe by file name)
  inbox/<CHANNEL>/<date>.json   per channel-day intake document
  manifest.json          counts, seed, parameters and per-file sha256
"""
import argparse
import csv
import hashlib
import json
import os
import random
from datetime import date, datetime, timedelta

CHANNELS = ["ALIPAY","WECHATPAY","UNIONPAY","VISA","MASTERCARD","JCB","AMEX","PAYPAL","STRIPE","KLARNA","GRABPAY","GCASH"]
CURRENCIES = {"CNY": 2, "USD": 2, "EUR": 2, "JPY": 0, "KRW": 0}
CUTOFF = {"ALIPAY":"23:00","WECHATPAY":"23:30","UNIONPAY":"22:30","VISA":"23:30","MASTERCARD":"23:30","JCB":"22:00",
          "AMEX":"23:30","PAYPAL":"23:30","STRIPE":"23:30","KLARNA":"22:30","GRABPAY":"23:00","GCASH":"23:00"}
FEE_BPS = {"ALIPAY":60,"WECHATPAY":60,"UNIONPAY":55,"VISA":150,"MASTERCARD":155,"JCB":160,"AMEX":190,"PAYPAL":240,
           "STRIPE":260,"KLARNA":290,"GRABPAY":210,"GCASH":220}
HOLIDAYS = {"2026-09-25","2026-10-01","2026-10-02","2026-10-03"}


def iso(d):
    return d.isoformat()


def parse_date(s):
    return date.fromisoformat(s)


def add_days(d, n):
    return d + timedelta(days=n)


def is_business_day(d):
    return d.weekday() < 5 and iso(d) not in HOLIDAYS


def next_business_day(d):
    while not is_business_day(d):
        d = add_days(d, 1)
    return d


def cutover_business_date(effective, hhmm, channel):
    """Effective date -> settlement business date using the channel cutoff."""
    cutoff = CUTOFF.get(channel, "23:30")
    return next_business_day(effective) if hhmm > cutoff else effective


def round_half_up(numerator, denominator):
    """Deterministic half-up integer division for non-negative numerators."""
    return (numerator * 2 + denominator) // (2 * denominator)


def fee_for(amount_minor, channel):
    return round_half_up(amount_minor * FEE_BPS[channel], 10000)


def fmt_minor(value, exponent):
    if exponent == 0:
        return str(value)
    sign = "-" if value < 0 else ""
    v = abs(value)
    return "%s%d.%0*d" % (sign, v // (10 ** exponent), exponent, v % (10 ** exponent))


def merchant_id(rng):
    return "M%05d" % rng.randrange(1, 3001)


def gen_ref(rng, business_date, channel, currency, seq):
    return "%s-%s-%s-%05d" % (channel[:3], business_date.strftime("%Y%m%d"), currency, seq)


def one_ref(rng, channel, business_date, currency, seq):
    """Return (ref dict, legs). A ref has 1..4 legs; ~8% are multi-leg."""
    exponent = CURRENCIES[currency]
    legs = 1
    r = rng.random()
    if r < 0.05:
        legs = 2
    elif r < 0.075:
        legs = 3
    elif r < 0.08:
        legs = 4
    base = 500 if exponent == 2 else 100
    span = 250000 if exponent == 2 else 50000
    amount = rng.randrange(base, span)
    if channel in ("VISA", "MASTERCARD", "AMEX", "JCB"):
        amount = rng.randrange(1000, 900000)
    direction = "REFUND" if rng.random() < 0.03 else "SALE"
    effective = business_date
    hhmm = "%02d:%02d" % (rng.randrange(6, 23), rng.randrange(0, 60))
    # 2% arrive after the channel cutoff and are booked next business day.
    if rng.random() < 0.02:
        hhmm = "23:59"
        effective = next_business_day(add_days(business_date, 1))
    ref = gen_ref(rng, business_date, channel, currency, seq)
    merchant = merchant_id(rng)
    rows = []
    remaining = amount
    for i in range(legs):
        if i == legs - 1:
            leg_amount = remaining
        else:
            leg_amount = max(1, remaining // (legs - i))
            remaining -= leg_amount
        fee = fee_for(leg_amount, channel)
        signed = -leg_amount if direction == "REFUND" else leg_amount
        signed_fee = -fee if direction == "REFUND" else fee
        rows.append({
            "channelRef": ref,
            "channel": channel,
            "businessDate": iso(business_date),
            "currency": currency,
            "direction": direction,
            "legNo": i + 1,
            "legCount": legs,
            "amount": fmt_minor(leg_amount, exponent),
            "fee": fmt_minor(fee, exponent),
            "merchantId": merchant,
            "effectiveDate": iso(effective),
            "effectiveTime": hhmm,
            "acquirerRef": "ACQ%07d" % rng.randrange(1, 9000000),
        })
    # integer currencies have no decimal point
    def minor(s):
        return int(s) if "." not in s else int(s.replace(".", ""))
    net = 0
    gross = 0
    fees = 0
    for r in rows:
        a = minor(r["amount"])
        f = minor(r["fee"])
        if direction == "REFUND":
            a, f = -a, -f
        gross += a
        fees += f
        net += a - f
    return ref, rows, net, gross, fees


def gen_channel_day(rng, channel, business_date, refs_per_currency, scale):
    transactions = []
    batches = []
    for currency in CURRENCIES:
        exponent = CURRENCIES[currency]
        k = max(1, int(round(refs_per_currency * scale)))
        refs = []
        seq = 0
        for _ in range(k):
            seq += 1
            ref, legs, net, gross, fee = one_ref(rng, channel, business_date, currency, seq)
            if not is_business_day(parse_date(legs[0]["effectiveDate"])):
                for r in legs:
                    r["effectiveDate"] = iso(next_business_day(parse_date(r["effectiveDate"])))
            refs.append((ref, legs, net, gross, fee))
        # 15-16 batches per channel-day-currency at full scale; keep proportional.
        per_batch = max(1, int(round(19 * scale)))
        for bi in range(0, len(refs), per_batch):
            chunk = refs[bi:bi + per_batch]
            batch_ref = "B-%s-%s-%s-%03d" % (channel[:3], business_date.strftime("%Y%m%d"), currency, bi // per_batch + 1)
            batches.append({
                "batchRef": batch_ref,
                "channel": channel,
                "businessDate": iso(business_date),
                "currency": currency,
                "expectedCount": len(chunk),
                "expectedNet": fmt_minor(sum(c[2] for c in chunk), exponent),
                "expectedNetMinor": sum(c[2] for c in chunk),
                "batchAccount": "ACQ-SETTLE",
            })
            for _, legs, _, _, _ in chunk:
                for r in legs:
                    r["batchRef"] = batch_ref
                    transactions.append(r)
    return transactions, batches


def legacy_row(txn):
    exponent = CURRENCIES[txn["currency"]]
    signed = int(txn["amount"].replace(".", "")) if exponent == 2 else int(txn["amount"])
    if txn["direction"] == "REFUND":
        signed = -signed
    return signed, txn


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for row in rows:
            w.writerow(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=16788)
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--start", default="2026-08-03")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--refs-per-currency-day", type=int, default=403)
    ap.add_argument("--legacy-only", action="store_true")
    ap.add_argument("--inbox-only", action="store_true")
    args = ap.parse_args()

    rng = random.Random("tessera:%d" % args.seed)
    start = parse_date(args.start)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.join(out, "legacy"), exist_ok=True)
    os.makedirs(os.path.join(out, "inbox"), exist_ok=True)

    inbox_manifest = []
    total_txns = 0
    total_batches = 0
    legacy_dir = os.path.join(out, "legacy")
    os.makedirs(legacy_dir, exist_ok=True)
    txn_header = ["channel_ref", "channel", "business_date", "currency", "direction", "leg_no", "leg_count",
                  "amount_minor", "fee_minor", "merchant_id", "effective_date", "effective_time", "batch_ref", "acquirer_ref"]
    batch_header = ["batch_ref", "channel", "business_date", "currency", "expected_count", "expected_net_minor", "matched", "source"]
    tx_handle = None
    batch_handle = None
    txn_writer = None
    batch_writer = None
    if not args.inbox_only:
        tx_handle = open(os.path.join(legacy_dir, "txns.csv"), "w", newline="", encoding="utf-8")
        batch_handle = open(os.path.join(legacy_dir, "batches.csv"), "w", newline="", encoding="utf-8")
        txn_writer = csv.writer(tx_handle)
        batch_writer = csv.writer(batch_handle)
        txn_writer.writerow(txn_header)
        batch_writer.writerow(batch_header)
    try:
        for day_index in range(args.days):
            business_date = add_days(start, day_index)
            if not is_business_day(business_date):
                continue
            for channel in CHANNELS:
                transactions, batches = gen_channel_day(rng, channel, business_date, args.refs_per_currency_day, args.scale)
                total_txns += len(transactions)
                total_batches += len(batches)
                if txn_writer is not None:
                    for t in transactions:
                        exponent = CURRENCIES[t["currency"]]
                        amount = int(t["amount"].replace(".", "")) if exponent == 2 else int(t["amount"])
                        fee = int(t["fee"].replace(".", "")) if exponent == 2 else int(t["fee"])
                        txn_writer.writerow([
                            t["channelRef"], t["channel"], t["businessDate"], t["currency"], t["direction"],
                            t["legNo"], t["legCount"], amount, fee, t["merchantId"], t["effectiveDate"], t["effectiveTime"],
                            t["batchRef"], t["acquirerRef"],
                        ])
                    for b in batches:
                        batch_writer.writerow([
                            b["batchRef"], b["channel"], b["businessDate"], b["currency"],
                            b["expectedCount"], b["expectedNetMinor"], 1, "LEGACY",
                        ])
                if not args.legacy_only:
                    doc = {
                        "schema": "tessera.inbox.v3",
                        "channel": channel,
                        "businessDate": iso(business_date),
                        "transactions": transactions,
                        "batches": batches,
                    }
                    path = os.path.join(out, "inbox", channel, iso(business_date) + ".json")
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    payload = json.dumps(doc, sort_keys=True, separators=(",", ":"))
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(payload)
                    inbox_manifest.append({
                        "path": os.path.relpath(path, out).replace(os.sep, "/"),
                        "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
                        "transactions": len(transactions),
                        "batches": len(batches),
                    })
    finally:
        if tx_handle is not None:
            tx_handle.close()
        if batch_handle is not None:
            batch_handle.close()

    if not args.inbox_only:
        write_csv(os.path.join(out, "legacy", "cases.csv"),
                  ["case_id","channel_ref","status","adjust_minor","note"],
                  [[i, "LEG-%06d" % i, "OPEN", 0, "legacy queue"] for i in range(1, 101)])
        write_csv(os.path.join(out, "legacy", "ledger.csv"),
                  ["entry_id","channel_ref","account","amount_minor","currency","entry_type"],
                  [[i, "LEG-%06d" % i, "MERCHANT-RECEIVABLE", 100 + i, "CNY", "ADJUST"] for i in range(1, 101)])
        write_csv(os.path.join(out, "legacy", "files.csv"),
                  ["file_name","digest","row_count"],
                  [["legacy-bootstrap.csv", "0" * 64, total_txns]])

    manifest = {
        "generator": "seedgen.py",
        "seed": args.seed,
        "days": args.days,
        "start": args.start,
        "end": iso(add_days(start, args.days - 1)),
        "scale": args.scale,
        "channels": CHANNELS,
        "currencies": CURRENCIES,
        "transactions": total_txns,
        "batches": total_batches,
        "inbox_files": len(inbox_manifest),
        "legacy": {
            "txns": "legacy/txns.csv",
            "batches": "legacy/batches.csv",
            "cases": "legacy/cases.csv",
            "ledger": "legacy/ledger.csv",
            "files": "legacy/files.csv",
        },
        "inbox": inbox_manifest,
    }
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"kind": "SEED", "out": out, "transactions": total_txns, "batches": total_batches,
                      "inboxFiles": len(inbox_manifest), "seed": args.seed}, separators=(",", ":")))


if __name__ == "__main__":
    main()
