#!/usr/bin/env bash
set -euo pipefail
bash /app/environment/scripts/bootstrap.sh >/tmp/check_p0_bootstrap.log 2>&1
pg_isready -q
mysqladmin ping --silent
pg="$(psql -h 127.0.0.1 -U tessera -d tessera_v3 -tAc 'show server_version' | tr -d ' ')"
my="$(mysql -N -B -utessera -e 'select version()')"
python3 -c 'import psycopg2, pymysql, pytest; print("drivers", psycopg2.__version__, pymysql.__version__, pytest.__version__)'
echo "postgres $pg"
echo "mysql $my"
case "$pg" in 16.*) ;; *) echo "unexpected postgres"; exit 1;; esac
case "$my" in 8.*) ;; *) echo "unexpected mysql"; exit 1;; esac
echo "P0 toolchain ok"
