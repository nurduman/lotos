#!/usr/bin/env bash
# Перенос данных с Render на этот сервер (один раз, при переезде). Подробно — deploy/README.md, раздел «Переезд».
#   RENDER_URL='postgresql://crm_owner:...@...render.com/crm' bash deploy/scripts/import_from_render.sh
# RENDER_URL — External Database URL из панели Render (база lotos-db → Connect). В истории команд не оставлять:
# перед командой поставьте пробел или выполните history -d.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RENDER_URL:?задайте RENDER_URL}"
docker compose up -d db backup
echo "1/4 роль приложения crm_app"
docker compose run --rm --no-deps app python bootstrap.py
echo "2/4 копия с Render"
docker compose exec -T -e SRC="$RENDER_URL" backup bash -c 'pg_dump -Fc --no-owner -d "$SRC" -f /backups/render-import.dump && ls -lh /backups/render-import.dump'
echo "3/4 восстановление"
docker compose exec -T backup bash -c 'pg_restore --no-owner --role=crm_owner --exit-on-error -d crm /backups/render-import.dump'
echo "4/4 запуск приложения (миграции применятся сами)"
docker compose up -d
docker compose exec -T backup psql -d crm -Atc "SELECT 'студий: '||count(*) FROM tenants UNION ALL SELECT 'заказов: '||count(*) FROM orders"
echo "готово: проверьте вход и данные, затем переключите DNS домена на этот сервер"
