# TesseraPay reconciliation migration plan (v1 → v3)

## AS-IS: v1 monolith on MySQL 8

The legacy settlement stack stores every transaction leg in `v1_txn`, batches in
`v1_batch`, a flat case queue in `v1_case`, and posts adjustments to
`v1_ledger` / `v1_outbox` / `v1_recon_ledger`. The legacy tables are kept
in `tessera_v1` as-is; the task never mutates `v1_txn`, `v1_batch`,
`v1_case`, `v1_ledger` or `v1_files`.

Known defects modelled by the v1 schema (all synthetic):

1. Intake deduplicates on `v1_files.file_name`; a renamed copy is ingested twice.
2. Amounts were compared as locale floats by the old nightly job; `v1_txn.amount_minor`
   is already integral here so the new code must not reintroduce float maths.
3. A multi-leg channel reference was compared leg-by-leg, producing false short
   batches; refund legs had the wrong sign and were treated as positive sales.
4. Late arrivals / corrections never reopened a closed case (`v1_case` has no
   parent link and no event log).
5. Repairs were written with an unconditional UPDATE; there is no maker/reviewer
   separation and no optimistic lock.
6. Re-running an adjustment inserted a second `v1_ledger` row (no unique key).
7. `v1_outbox` has a primary key on `dedupe_key`, but the old writer inserted
   the ledger rows before checking whether the outbox insert was a duplicate.
8. Backfill was cron-based over whole CSVs with no watermark; a crash restarts
   from day one.
9. No shadow comparison or channel-level cutover gate existed.

## TO-BE: v3 services on PostgreSQL 16

The reference package splits the monolith into four cooperating services plus a
migration plane (all inside `solution/tesserarecon`):

| Module | Service | Tables |
| --- | --- | --- |
| `inbox.py`, `money.py` | Inbox (validate, canonical digest, idempotent intake) | `inbox_files`, `inbox_txns`, `batches` |
| `matcher.py` | Matcher (direct ref → net reconstruction → exception) | `matches`, `match_legs`, `match_candidates`, `cases` |
| `cases.py`, `journal.py` | Case + journal (four-eyes, optimistic lock, append-only, balanced postings) | `cases`, `case_events`, `journal_posts`, `journal_lines`, `outbox` |
| `outbox.py` | Outbox relay to legacy MySQL | `outbox` → `v1_outbox`, `v1_recon_ledger` |
| `backfill.py`, `shadow.py`, `cutover.py` | Migration plane | `backfill_runs`, `backfill_days`, `shadow_days`, `cutover_events`, `rollback_receipts` |
| `cli.py`, `queries.py`, `store.py`, `config.py`, `errors.py`, `legacy.py` | Contract surface and helpers | — |

## Invariants

* **Money is integral.** Decimal strings are parsed by grammar, never by
  `float`; zero-decimal JPY/KRW reject fractions; refunds are `-amount + fee`.
* **Exactly once.** Postgres unique keys (`inbox_files.digest`,
  `journal_posts.idempotency_key`, `outbox.dedupe_key`) and MySQL primary keys
  (`v1_outbox.dedupe_key`) provide at-most-once effects; retries after a lost ack
  return the original result or count as duplicates.
* **Day atomicity.** A match run and each backfilled day are committed as one
  transaction with the watermark; a crash resumes after the last committed day.
* **Audit by construction.** `case_events` is append-only (trigger rejects
  UPDATE/DELETE); reopen creates a new case linked by `parent_case_id`.
* **Cutover is earned.** A channel goes live only after
  `shadow.minConsecutiveCleanDays` (14) consecutive clean business days, skipping
  weekends and configured holidays. Rollback produces a durable receipt and
  leaves v1 authoritative.

## Phasing

The delivery phases P0..P8 (contract → engine bring-up → schema → inbox →
matcher → cases → journal → outbox → backfill/shadow → cutover) are described
in `docs/phases.md` with their dependency graph. Parallelisation: after P3 the
backfill/shadow line (P7) can proceed independently of cases/journal/outbox
(P4→P5→P6).
