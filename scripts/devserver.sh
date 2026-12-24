#!/bin/bash
# Сбрасывает тестовую БД и запускает приложение на настоящем Postgres (для e2e). Порт 8765.
cd "$(dirname "$0")/../backend"
pkill -f "tests/server.py" 2>/dev/null; sleep 1
python3 -c "import conftest; conftest.reset_db()" || exit 1
# лимиты запросов ослаблены: сценарии делают сотни запросов в минуту с одного адреса (проверка лимитов — tests/test_rate_limits.py)
PHOTO_DIR=${PHOTO_DIR:-/tmp/lotos-dev-photos} RATE_LIMIT_SCALE=${RATE_LIMIT_SCALE:-1000} PGHOST=/tmp/pg PGPORT=54329 nohup python3 tests/server.py 8765 > /tmp/server.log 2>&1 &
for i in $(seq 1 60); do curl -sf localhost:8765/api/health >/dev/null && exit 0; sleep 0.5; done
echo "сервер не поднялся"; cat /tmp/server.log; exit 1
