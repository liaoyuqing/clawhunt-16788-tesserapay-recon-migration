-- TesseraPay Recon v3 canonical schema (PostgreSQL 16)
-- All money is integer minor units. Zero-decimal currencies use exponent 0.

CREATE TABLE recon_config (
    key         text PRIMARY KEY,
    value       jsonb NOT NULL,
    loaded_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE inbox_files (
    file_id       bigserial PRIMARY KEY,
    digest        char(64) NOT NULL UNIQUE,
    file_name     text NOT NULL,
    channel       text NOT NULL,
    business_date date NOT NULL,
    row_count     integer NOT NULL,
    status        text NOT NULL CHECK (status IN ('INGESTED','DUPLICATE','REJECTED')),
    ingested_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE inbox_txns (
    txn_id         bigserial PRIMARY KEY,
    file_id        bigint NOT NULL REFERENCES inbox_files(file_id),
    channel        text NOT NULL,
    channel_ref    text NOT NULL,
    business_date  date NOT NULL,
    currency       text NOT NULL,
    amount_minor   bigint NOT NULL,
    fee_minor      bigint NOT NULL DEFAULT 0,
    direction      text NOT NULL CHECK (direction IN ('SALE','REFUND')),
    leg_no         integer NOT NULL CHECK (leg_no BETWEEN 1 AND 4),
    leg_count      integer NOT NULL CHECK (leg_count BETWEEN 1 AND 4),
    effective_date date NOT NULL,
    effective_time text NOT NULL,
    batch_ref      text,
    status         text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','MATCHED','EXCEPTION')),
    raw            jsonb NOT NULL,
    UNIQUE (file_id, channel_ref, leg_no)
);
CREATE INDEX inbox_txns_group_idx ON inbox_txns (channel, business_date, currency, channel_ref);

CREATE TABLE batches (
    batch_id           bigserial PRIMARY KEY,
    batch_ref          text NOT NULL,
    channel            text NOT NULL,
    business_date      date NOT NULL,
    currency           text NOT NULL,
    expected_count     integer,
    expected_net_minor bigint NOT NULL,
    status             text NOT NULL DEFAULT 'OPEN',
    UNIQUE (channel, business_date, batch_ref)
);

CREATE TABLE matches (
    match_id        bigserial PRIMARY KEY,
    batch_id        bigint REFERENCES batches(batch_id),
    channel         text NOT NULL,
    business_date   date NOT NULL,
    currency        text NOT NULL,
    batch_ref       text NOT NULL,
    ref_count       integer NOT NULL,
    leg_count       integer NOT NULL,
    gross_minor     bigint NOT NULL,
    fee_minor       bigint NOT NULL,
    net_minor       bigint NOT NULL,
    status          text NOT NULL CHECK (status IN ('MATCHED','SHORT','OVER','AMBIGUOUS','DUPLICATE')),
    rule            text NOT NULL,
    candidate_count integer NOT NULL DEFAULT 0
);

CREATE TABLE match_legs (
    match_id bigint NOT NULL REFERENCES matches(match_id),
    txn_id   bigint NOT NULL REFERENCES inbox_txns(txn_id),
    PRIMARY KEY (match_id, txn_id)
);

CREATE TABLE match_candidates (
    match_id      bigint NOT NULL REFERENCES matches(match_id),
    candidate_no  integer NOT NULL,
    refs          jsonb NOT NULL,
    leg_count     integer NOT NULL,
    net_minor     bigint NOT NULL,
    PRIMARY KEY (match_id, candidate_no)
);

CREATE TABLE cases (
    case_id            bigserial PRIMARY KEY,
    chain_id           text NOT NULL,
    parent_case_id     bigint REFERENCES cases(case_id),
    version            integer NOT NULL,
    match_id           bigint REFERENCES matches(match_id),
    channel            text NOT NULL,
    business_date      date NOT NULL,
    currency           text NOT NULL,
    status             text NOT NULL CHECK (status IN ('OPEN','APPROVED','CLOSED','REOPENED')),
    maker              text NOT NULL,
    reviewer           text,
    adjust_minor       bigint NOT NULL DEFAULT 0,
    reason             text NOT NULL,
    optimistic_version integer NOT NULL DEFAULT 1,
    created_at         timestamptz NOT NULL DEFAULT now(),
    closed_at          timestamptz,
    UNIQUE (chain_id, version)
);

CREATE TABLE case_events (
    seq      bigserial PRIMARY KEY,
    case_id  bigint NOT NULL REFERENCES cases(case_id),
    type     text NOT NULL,
    actor    text NOT NULL,
    at       timestamptz NOT NULL DEFAULT now(),
    payload  jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE FUNCTION reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only: % on % is forbidden', TG_OP, TG_TABLE_NAME;
END $$;

CREATE TRIGGER case_events_append_only BEFORE UPDATE OR DELETE ON case_events
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();

CREATE TABLE journal_posts (
    post_id         bigserial PRIMARY KEY,
    idempotency_key text NOT NULL UNIQUE,
    case_id         bigint NOT NULL REFERENCES cases(case_id),
    currency        text NOT NULL,
    amount_minor    bigint NOT NULL,
    posted_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE journal_lines (
    line_id      bigserial PRIMARY KEY,
    post_id      bigint NOT NULL REFERENCES journal_posts(post_id),
    account      text NOT NULL,
    debit_minor  bigint NOT NULL DEFAULT 0,
    credit_minor bigint NOT NULL DEFAULT 0,
    currency     text NOT NULL,
    CHECK (debit_minor >= 0 AND credit_minor >= 0),
    CHECK ((debit_minor > 0) <> (credit_minor > 0))
);

CREATE TRIGGER journal_posts_append_only BEFORE UPDATE OR DELETE ON journal_posts
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();
CREATE TRIGGER journal_lines_append_only BEFORE UPDATE OR DELETE ON journal_lines
    FOR EACH ROW EXECUTE FUNCTION reject_mutation();

CREATE TABLE outbox (
    outbox_id   bigserial PRIMARY KEY,
    dedupe_key  text NOT NULL UNIQUE,
    aggregate   text NOT NULL,
    event       text NOT NULL,
    payload     jsonb NOT NULL,
    status      text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','FAILED')),
    attempts    integer NOT NULL DEFAULT 0,
    created_at  timestamptz NOT NULL DEFAULT now(),
    sent_at     timestamptz
);

CREATE TABLE backfill_runs (
    run_id      bigserial PRIMARY KEY,
    from_date   date NOT NULL,
    to_date     date NOT NULL,
    watermark   date,
    status      text NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','DONE','FAILED')),
    days_done   integer NOT NULL DEFAULT 0,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (from_date, to_date)
);

CREATE TABLE shadow_days (
    business_date date NOT NULL,
    channel       text NOT NULL,
    currency      text NOT NULL,
    v1_refs       bigint NOT NULL,
    v3_refs       bigint NOT NULL,
    v1_net_minor  bigint NOT NULL,
    v3_net_minor  bigint NOT NULL,
    diff_minor    bigint NOT NULL,
    checked_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_date, channel, currency)
);

CREATE TABLE backfill_days (
    run_id         bigint NOT NULL REFERENCES backfill_runs(run_id),
    business_date  date NOT NULL,
    transactions   bigint NOT NULL,
    batches        bigint NOT NULL,
    matched        bigint NOT NULL,
    exceptions     bigint NOT NULL,
    status         text NOT NULL,
    PRIMARY KEY (run_id, business_date)
);

CREATE TABLE cutover_events (
    event_id     bigserial PRIMARY KEY,
    channel      text NOT NULL,
    event        text NOT NULL CHECK (event IN ('CHANNEL_SHADOW','CHANNEL_LIVE','CHANNEL_ROLLBACK')),
    business_date date,
    actor        text NOT NULL DEFAULT 'ops',
    payload      jsonb NOT NULL DEFAULT '{}'::jsonb,
    at           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rollback_receipts (
    receipt_id       bigserial PRIMARY KEY,
    channel          text NOT NULL,
    cutover_event_id bigint NOT NULL REFERENCES cutover_events(event_id),
    reason           text NOT NULL,
    receipt          jsonb NOT NULL,
    at               timestamptz NOT NULL DEFAULT now()
);
