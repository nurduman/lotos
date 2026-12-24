#!/usr/bin/env bash
# Печатает новые случайные секреты для deploy/.env. Запускать один раз на сервере:
#   bash deploy/scripts/gen_secrets.sh >> deploy/.env
# BACKUP_PASSPHRASE сохраните ещё и вне сервера (менеджер паролей): без него копии во внешнем хранилище не расшифровать.
set -euo pipefail
gen() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-"$1"; }
echo "DB_OWNER_PASSWORD=$(gen 32)"
echo "APP_DB_PASSWORD=$(gen 32)"
echo "JWT_SECRET=$(gen 48)"
echo "BACKUP_PASSPHRASE=$(gen 40)"
