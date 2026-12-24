#!/bin/sh
# Отправка копий во внешнее хранилище (S3-совместимое, например объектное хранилище провайдера в РК).
# Файлы шифруются на сервере (rclone crypt) паролем BACKUP_PASSPHRASE: хранилище видит только зашифрованные данные.
# Раз в час: досылает новые копии, удаляет во внешнем хранилище копии старше OFFSITE_KEEP_DAYS,
# сообщает об успехе на HEALTHCHECK_URL (если нет сигнала больше суток — сервис мониторинга присылает тревогу).
if [ -z "$OFFSITE_TYPE" ] || [ -z "$BACKUP_PASSPHRASE" ]; then
  echo "внешнее хранилище не настроено (OFFSITE_TYPE, BACKUP_PASSPHRASE) — копии только на этом сервере"
  exec sleep infinity
fi

export RCLONE_CONFIG_STORE_TYPE="$OFFSITE_TYPE"
if [ "$OFFSITE_TYPE" = "s3" ]; then
  export RCLONE_CONFIG_STORE_PROVIDER=Other
  export RCLONE_CONFIG_STORE_ENDPOINT="$OFFSITE_ENDPOINT"
  export RCLONE_CONFIG_STORE_ACCESS_KEY_ID="$OFFSITE_ACCESS_KEY"
  export RCLONE_CONFIG_STORE_SECRET_ACCESS_KEY="$OFFSITE_SECRET_KEY"
  export RCLONE_CONFIG_STORE_REGION="${OFFSITE_REGION:-us-east-1}"
  export RCLONE_CONFIG_STORE_NO_CHECK_BUCKET=true
fi
export RCLONE_CONFIG_SAFE_TYPE=crypt
export RCLONE_CONFIG_SAFE_REMOTE="store:${OFFSITE_BUCKET}/lotos"
RCLONE_CONFIG_SAFE_PASSWORD=$(rclone obscure "$BACKUP_PASSPHRASE")
export RCLONE_CONFIG_SAFE_PASSWORD

once() {
  if rclone copy /backups safe:db --include 'lotos-*.dump' --include 'photos-*.tar.gz' --include STATUS \
       && rclone delete safe:db --min-age "${OFFSITE_KEEP_DAYS:-30}d" --include 'lotos-*.dump' --include 'photos-*.tar.gz'; then
    echo "$(date '+%F %T') копии отправлены во внешнее хранилище"
    # сигнал «живы» — только если последняя ночная копия успешна
    if [ -n "$HEALTHCHECK_URL" ] && grep -q '^OK' /backups/STATUS 2>/dev/null; then
      wget -q -T 10 -O /dev/null "$HEALTHCHECK_URL" || echo "не удалось отправить сигнал на HEALTHCHECK_URL"
    fi
  else
    echo "$(date '+%F %T') ОШИБКА отправки во внешнее хранилище"
  fi
}

if [ "${1:-}" = "now" ]; then once; exit 0; fi
while true; do once; sleep 3600; done
