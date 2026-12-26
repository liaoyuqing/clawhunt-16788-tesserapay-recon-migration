-- TesseraPay Recon v1 legacy schema (MySQL 8.0). Synthetic data only.
CREATE TABLE IF NOT EXISTS v1_files (
  file_name   varchar(255) PRIMARY KEY,
  digest      char(64) NOT NULL,
  row_count   int NOT NULL,
  loaded_at   datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS v1_txn (
  txn_id        bigint NOT NULL AUTO_INCREMENT PRIMARY KEY,
  channel_ref   varchar(64) NOT NULL,
  channel       varchar(32) NOT NULL,
  business_date date NOT NULL,
  currency      char(3) NOT NULL,
  direction     enum('SALE','REFUND') NOT NULL,
  leg_no        tinyint NOT NULL,
  leg_count     tinyint NOT NULL,
  amount_minor  bigint NOT NULL,
  fee_minor     bigint NOT NULL,
  merchant_id   varchar(16) NOT NULL,
  effective_date date NOT NULL,
  effective_time varchar(5) NOT NULL,
  batch_ref     varchar(64),
  acquirer_ref  varchar(24),
  KEY k_ref (channel_ref),
  KEY k_day (channel, business_date, currency)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS v1_batch (
  batch_ref          varchar(64) PRIMARY KEY,
  channel            varchar(32) NOT NULL,
  business_date      date NOT NULL,
  currency           char(3) NOT NULL,
  expected_count     int,
  expected_net_minor bigint NOT NULL,
  matched            tinyint NOT NULL DEFAULT 0,
  source             varchar(16) NOT NULL,
  KEY k_day (channel, business_date, currency)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS v1_case (
  case_id      bigint NOT NULL AUTO_INCREMENT PRIMARY KEY,
  channel_ref  varchar(64) NOT NULL,
  status       enum('OPEN','CLOSED') NOT NULL,
  adjust_minor bigint NOT NULL DEFAULT 0,
  note         varchar(255) NOT NULL,
  closed_at    datetime
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS v1_ledger (
  entry_id     bigint NOT NULL AUTO_INCREMENT PRIMARY KEY,
  channel_ref  varchar(64) NOT NULL,
  account      varchar(64) NOT NULL,
  amount_minor bigint NOT NULL,
  currency     char(3) NOT NULL,
  entry_type   varchar(16) NOT NULL,
  posted_at    datetime NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Reverse-sync target for the v3 outbox and rollback receipts.
CREATE TABLE IF NOT EXISTS v1_outbox (
  dedupe_key   varchar(160) PRIMARY KEY,
  post_id      bigint,
  case_id      bigint,
  amount_minor bigint NOT NULL,
  currency     char(3) NOT NULL,
  posted_at    datetime NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS v1_recon_ledger (
  entry_id     bigint NOT NULL AUTO_INCREMENT PRIMARY KEY,
  dedupe_key   varchar(160) NOT NULL,
  channel      varchar(32) NOT NULL,
  business_date date NOT NULL,
  account      varchar(64) NOT NULL,
  debit_minor  bigint NOT NULL DEFAULT 0,
  credit_minor bigint NOT NULL DEFAULT 0,
  currency     char(3) NOT NULL,
  posted_at    datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY k_dedupe (dedupe_key),
  KEY k_day (channel, business_date, currency)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
