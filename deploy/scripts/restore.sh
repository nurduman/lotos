#!/usr/bin/env bash
# Восстановление базы из копии. ВНИМАНИЕ: заменяет текущие данные. Перед этим делается свежая копия текущей базы.
#   bash deploy/scripts/restore.sh lotos-20270115-0300.dump        # файл из тома копий на сервере
#   bash deploy/scripts/restore.sh /path/to/file.dump              # файл на диске сервера
set -euo pipefail
cd "$(dirname "$0")/.."
src=${1:?укажите файл копии}
read -r -p "Заменить данные рабочей базы копией $src? Напишите ДА: " ok
[ "$ok" = "ДА" ] || { echo "отменено"; exit 1; }
docker compose exec -T backup bash /scripts/backup.sh now || echo "свежую копию сделать не удалось — продолжаю"
if [ -f "$src" ]; then
  docker compose cp "$src" backup:/tmp/restore.dump; path=/tmp/restore.dump
else
  path=/backups/$(basename "$src")
fi
docker compose stop app
docker compose exec -T backup bash -c "dropdb --if-exists crm_new && createdb crm_new && pg_restore --no-owner --exit-on-error -d crm_new $path"
docker compose exec -T backup psql -d postgres -v ON_ERROR_STOP=1 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='crm' AND pid<>pg_backend_pid()" \
  -c "ALTER DATABASE crm RENAME TO crm_old_$(date +%Y%m%d%H%M)" -c "ALTER DATABASE crm_new RENAME TO crm"
docker compose start app
echo "готово. Прежняя база сохранена как crm_old_*; удалить, когда убедитесь: DROP DATABASE crm_old_..."
