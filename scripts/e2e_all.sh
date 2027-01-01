#!/bin/bash
# Все браузерные сценарии подряд, каждый — на чистой базе (dev-сервер сбрасывается). Код выхода ≠ 0, если упал хотя бы один.
# Запуск: bash scripts/e2e_all.sh   (Chrome: CHROME=/путь/к/chrome; снимки — в E2E_OUT или /tmp/e2e-shots)
cd "$(dirname "$0")/.."
export DGIS_API_URL=http://127.0.0.1:8798/3.0 DGIS_API_KEY=test-2gis-key  # 2GIS — заглушка из e2e/address.py
export KASPI_API_URL=http://127.0.0.1:8799/shop/api/v2  # Kaspi — никуда наружу: проверяется только ошибка связи
fail=()
for s in full edge order_card profiles loyalty kanban testers_feedback notifications cash photos branches status_pay order_form2 stock_docs stock_docs2 services first_steps repeat_reopen address stock_roles redesign sprint1 florist_questions i18n; do
  bash scripts/devserver.sh >/dev/null || { fail+=("$s (сервер)"); continue; }
  out=$(timeout 600 python3 "e2e/$s.py" 2>&1); code=$?
  echo "== $s: $(echo "$out" | grep -E 'ИТОГО' | tail -1)"
  if [ $code -ne 0 ]; then fail+=("$s"); echo "$out" | grep -E '^FAIL|Traceback|Error' | head -20; fi
done
pkill -f "tests/server.py 8765" 2>/dev/null
if [ ${#fail[@]} -gt 0 ]; then echo "УПАЛИ: ${fail[*]}"; exit 1; fi
echo "Все браузерные сценарии пройдены"
