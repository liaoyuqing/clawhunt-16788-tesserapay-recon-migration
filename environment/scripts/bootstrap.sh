#!/usr/bin/env bash
# Start PostgreSQL 16 and MySQL 8 inside the task container and ensure the
# tessera role/databases exist. Idempotent: safe to call on every start.
set -euo pipefail

PG_VERSION=16
PG_HBA="/etc/postgresql/$PG_VERSION/main/pg_hba.conf"

if ! pg_isready -q 2>/dev/null; then
  pg_ctlcluster "$PG_VERSION" main start || true
fi
for _ in $(seq 1 30); do
  pg_isready -q && break
  sleep 1
done

cat > "$PG_HBA" <<'HBA'
local   all             all                                     trust
host    all             all             127.0.0.1/32            trust
host    all             all             ::1/128                 trust
HBA
pg_ctlcluster "$PG_VERSION" main reload

su postgres -c "psql -tAc \"SELECT 1 FROM pg_roles WHERE rolname='tessera'\"" | grep -q 1 || \
  su postgres -c "psql -c \"CREATE ROLE tessera LOGIN SUPERUSER\""
su postgres -c "psql -tAc \"SELECT 1 FROM pg_database WHERE datname='tessera_v3'\"" | grep -q 1 || \
  su postgres -c "createdb -O tessera tessera_v3"

if ! mysqladmin ping --silent 2>/dev/null; then
  service mysql start || true
fi
for _ in $(seq 1 60); do
  mysqladmin ping --silent 2>/dev/null && break
  sleep 1
done

mysql -uroot <<'SQL'
CREATE DATABASE IF NOT EXISTS tessera_v1 CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'tessera'@'localhost' IDENTIFIED WITH mysql_native_password BY '';
CREATE USER IF NOT EXISTS 'tessera'@'%' IDENTIFIED WITH mysql_native_password BY '';
ALTER USER 'tessera'@'localhost' IDENTIFIED WITH mysql_native_password BY '';
GRANT ALL PRIVILEGES ON tessera_v1.* TO 'tessera'@'localhost';
GRANT ALL PRIVILEGES ON tessera_v1.* TO 'tessera'@'%';
SET GLOBAL local_infile=1;
FLUSH PRIVILEGES;
SQL

mysql -uroot tessera_v1 < /app/environment/schemas/v1.mysql.sql
echo "bootstrap complete"
