#!/usr/bin/env bash
# Каждую ночь в BACKUP_HOUR (по Алматы): копия базы, проверка восстановления в отдельную базу, чистка старых копий.
# Ручной запуск сейчас: docker compose exec backup bash /scripts/backup.sh now
set -uo pipefail
DIR=/backups
mkdir -p "$DIR"

run_once() {
  local ts file tmp check
  ts=$(date +%Y%m%d-%H%M)
  file="$DIR/lotos-$ts.dump"
  tmp="$file.part"
  echo "$(date '+%F %T') копия базы → $file"
  if ! pg_dump -Fc -Z 6 -f "$tmp"; then
    echo "$(date '+%F %T') ОШИБКА: pg_dump не удался"; rm -f "$tmp"; echo "FAIL $(date -Iseconds) pg_dump" > "$DIR/STATUS"; return 1
  fi
  mv "$tmp" "$file"

  # проверка: копия восстанавливается и в ней есть данные
  check=lotos_restore_check
  dropdb --if-exists "$check" && createdb "$check"
  if pg_restore --no-owner --exit-on-error -d "$check" "$file" >/dev/null 2>"$DIR/restore.log"; then
    local n
    n=$(psql -d "$check" -Atc "SELECT (SELECT count(*) FROM tenants)||' студий, '||(SELECT count(*) FROM orders)||' заказов'")
    echo "$(date '+%F %T') восстановление проверено: $n"
    echo "OK $(date -Iseconds) $(basename "$file") $(du -h "$file" | cut -f1) $n" > "$DIR/STATUS"
  else
    echo "$(date '+%F %T') ОШИБКА: копия не восстанавливается, см. $DIR/restore.log"
    echo "FAIL $(date -Iseconds) restore $(basename "$file")" > "$DIR/STATUS"
    dropdb --if-exists "$check"; return 1
  fi
  dropdb --if-exists "$check"

  # фото букетов: архив раз в сутки (только если папка не пуста)
  if [ -d /photos ] && [ -n "$(ls -A /photos 2>/dev/null)" ]; then
    tar -C /photos -czf "$DIR/photos-$ts.tar.gz.part" . && mv "$DIR/photos-$ts.tar.gz.part" "$DIR/photos-$ts.tar.gz"
  fi

  find "$DIR" -name 'lotos-*.dump' -mtime +"${BACKUP_KEEP_DAYS:-14}" -delete
  find "$DIR" -name 'photos-*.tar.gz' -mtime +3 -delete  # фото меняются мало: держим последние дни, полная история — во внешнем хранилище
}

if [ "${1:-}" = "now" ]; then
  run_once; exit $?
fi

echo "резервные копии: каждый день в ${BACKUP_HOUR:-3}:00, хранить ${BACKUP_KEEP_DAYS:-14} дней"
while true; do
  now=$(date +%s)
  next=$(date -d "today ${BACKUP_HOUR:-3}:00" +%s)
  [ "$next" -le "$now" ] && next=$(date -d "tomorrow ${BACKUP_HOUR:-3}:00" +%s)
  sleep $((next - now))
  run_once || true
done
