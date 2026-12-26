# Environment inventory

## Configuration (`environment/config/recon.json`)

* Version `3.0`; seed `16788`.
* 12 acquiring channels: ALIPAY, WECHATPAY, UNIONPAY, VISA, MASTERCARD, JCB,
  AMEX, PAYPAL, STRIPE, KLARNA, GRABPAY, GCASH.
* 5 currencies with minor exponents: CNY 2, USD 2, EUR 2, JPY 0, KRW 0.
* Business calendar 2026-08-03 .. 2026-10-31 (90 calendar days); holidays
  2026-09-25 and 2026-10-01..03; weekends excluded from settlement.
* Per-channel cutoffs 22:00–23:30 (late legs are flagged `effectiveDate` +
  `effectiveTime` after cutoff).
* Limits: `maxAdjustmentMinor = 5000000`; multi-leg `maxLegs = 4`;
  `shadow.minConsecutiveCleanDays = 14`.

## PostgreSQL v3 schema (17 tables)

`recon_config`, `inbox_files`, `inbox_txns`, `batches`, `matches`,
`match_legs`, `match_candidates`, `cases`, `case_events`,
`journal_posts`, `journal_lines`, `outbox`, `backfill_runs`,
`backfill_days`, `shadow_days`, `cutover_events`, `rollback_receipts`.

Unique keys that carry correctness: `inbox_files.digest`,
`inbox_txns(file_id, channel_ref, leg_no)`, `batches(channel, business_date, batch_ref)`,
`cases(chain_id, version)`, `journal_posts.idempotency_key`, `outbox.dedupe_key`,
`backfill_runs(from_date, to_date)`. `case_events` has a BEFORE UPDATE OR DELETE
trigger that raises `append-only`.

## MySQL v1 schema (7 tables)

`v1_files`, `v1_txn`, `v1_batch`, `v1_case`, `v1_ledger`, `v1_outbox`,
`v1_recon_ledger`.

## Synthetic corpus (image build, seed 16788)

Measured on the build host (`docker exec tessera-dev bash ... seedgen.py --days 90 --scale 1.0`):

| Artefact | Count |
| --- | --- |
| Transactions (legs) | 1,671,766 |
| Settlement batches | 81,840 |
| Inbox documents | 744 (12 channels × 62 business days) |
| Legacy CSV bytes on disk | 724 MB total seed directory |

The proposal text quoted an estimate of "2.4M rows / 84k batches". The measured
generator output is 1,671,766 transaction legs plus 81,840 batches (≈1.75M
legacy rows, or ≈2.5M including the 744 inbox documents and other artefacts).
We report the measured numbers rather than the estimate; see `REVIEW.md`.
