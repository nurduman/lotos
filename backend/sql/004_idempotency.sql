-- 004_idempotency.sql — повторная отправка формы не создаёт второй заказ или вторую операцию (RM-02).
-- form_id — идентификатор формы заказа из интерфейса; idem — ключ повтора финансовой операции.
-- Обе колонки необязательны: старые клиенты работают как раньше.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS form_id text
  CHECK (form_id IS NULL OR (length(form_id) BETWEEN 8 AND 40 AND form_id ~ '^[A-Za-z0-9-]+$'));
CREATE UNIQUE INDEX IF NOT EXISTS orders_form_uq ON orders (tenant_id, form_id) WHERE form_id IS NOT NULL;

ALTER TABLE fin_entries ADD COLUMN IF NOT EXISTS idem text
  CHECK (idem IS NULL OR (length(idem) BETWEEN 8 AND 40 AND idem ~ '^[A-Za-z0-9-]+$'));
CREATE UNIQUE INDEX IF NOT EXISTS fin_entries_idem_uq ON fin_entries (tenant_id, idem) WHERE idem IS NOT NULL;
