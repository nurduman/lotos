#!/bin/bash
# Поднимает одноразовый кластер PostgreSQL 16 для CI (от текущего пользователя, без sudo):
# сокет в $PGHOST, TCP на 127.0.0.1:$PGPORT, суперпользователь postgres, вход без пароля (только локально).
set -euo pipefail
PGBIN=${PGBIN:-/usr/lib/postgresql/16/bin}
PGHOST=${PGHOST:-/tmp/pg}
PGPORT=${PGPORT:-54329}
mkdir -p "$PGHOST"
"$PGBIN/initdb" -D "$PGHOST/data" -U postgres --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
"$PGBIN/pg_ctl" -D "$PGHOST/data" -o "-p $PGPORT -k $PGHOST -c listen_addresses=127.0.0.1" -l "$PGHOST/log" -w start
psql() { "$PGBIN/psql" -X -q -v ON_ERROR_STOP=1 -h "$PGHOST" -p "$PGPORT" -U postgres "$@"; }
psql -d postgres -c "CREATE ROLE crm_owner LOGIN CREATEDB CREATEROLE"
psql -d postgres -f backend/sql/000_roles.sql
# как на Render: владелец БД может задать пароль crm_app (bootstrap.py), но не действует от её имени
psql -d postgres -c "GRANT crm_app TO crm_owner WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"
echo "Postgres готов: host=$PGHOST port=$PGPORT"
