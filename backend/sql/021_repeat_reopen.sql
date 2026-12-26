-- Этап 5 (PRD-4, PRD-5): повторные продажи и возврат заказа из «Выполнен». Идемпотентно.
-- orders.reopened — сколько раз директор возвращал заказ из «Выполнен» (метка на карточке и доске; причина — в истории).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS reopened int NOT NULL DEFAULT 0;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_reopened_chk CHECK (reopened >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- «Год назад заказывал(а)»: напоминание, которое менеджер скрыл («Скрыть»). Только добавление — история не переписывается.
CREATE TABLE IF NOT EXISTS anniv_hidden (
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  order_id   uuid NOT NULL,
  at         timestamptz NOT NULL DEFAULT now(),
  actor_name text NOT NULL DEFAULT '',
  PRIMARY KEY (tenant_id, order_id),
  FOREIGN KEY (tenant_id, order_id) REFERENCES orders (tenant_id, id) ON DELETE CASCADE
);
ALTER TABLE anniv_hidden ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON anniv_hidden;
CREATE POLICY tenant_isolation ON anniv_hidden FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON anniv_hidden TO crm_app;

-- фильтр клиентов: выполненные заказы клиента за период
CREATE INDEX IF NOT EXISTS orders_client_done_idx ON orders (tenant_id, client_id, due_date) WHERE status = 'done';
