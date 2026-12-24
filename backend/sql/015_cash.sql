-- Касса: каждое поступление денег по заказу — отдельная строка (способ, время, кто принял, чек),
-- сверка дня с отчётом кассы студии (Z-отчёт). Формулы финансов не меняются: таблицы только для сверки. Идемпотентно.

CREATE TABLE IF NOT EXISTS payments (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  order_id    uuid NOT NULL,
  amount      bigint NOT NULL CHECK (amount <> 0 AND abs(amount) <= 100000000),  -- минус: исправление или возврат
  method      text NOT NULL DEFAULT '',
  at          timestamptz NOT NULL DEFAULT now(),
  actor_id    uuid,
  actor_name  text NOT NULL DEFAULT '',
  receipt     text NOT NULL DEFAULT '' CHECK (length(receipt) <= 40),   -- '' — чек не отмечен; иначе номер чека или «выбит»
  receipt_at  timestamptz,
  legacy      boolean NOT NULL DEFAULT false,                          -- перенесено из заказов до появления кассы
  FOREIGN KEY (tenant_id, order_id) REFERENCES orders (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS payments_day_idx ON payments (tenant_id, at);
CREATE INDEX IF NOT EXISTS payments_order_idx ON payments (tenant_id, order_id);
ALTER TABLE payments ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON payments;
CREATE POLICY tenant_isolation ON payments FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON payments TO crm_app;
GRANT UPDATE (receipt, receipt_at) ON payments TO crm_app;  -- сумму и способ задним числом не поменять

CREATE TABLE IF NOT EXISTS cash_closings (
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  day         date NOT NULL,
  sums        jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"Наличные": 120000, "Карта": 45000, ...} из отчёта кассы
  note        text NOT NULL DEFAULT '' CHECK (length(note) <= 300),
  actor_id    uuid,
  actor_name  text NOT NULL DEFAULT '',
  at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, day)
);
ALTER TABLE cash_closings ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON cash_closings;
CREATE POLICY tenant_isolation ON cash_closings FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT, UPDATE ON cash_closings TO crm_app;

-- запись поступления при любом изменении «Внесено» в заказе (форма, касса, Kaspi, демо): ни один путь не пропустит
CREATE OR REPLACE FUNCTION orders_payment_log() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  d bigint := COALESCE(NEW.paid, 0) - CASE WHEN TG_OP = 'UPDATE' THEN COALESCE(OLD.paid, 0) ELSE 0 END;
  uid uuid := NULLIF(current_setting('app.user_id', true), '')::uuid;
BEGIN
  IF d <> 0 THEN
    INSERT INTO payments (tenant_id, order_id, amount, method, actor_id, actor_name, at)
    VALUES (NEW.tenant_id, NEW.id, d, COALESCE(NEW.pay_method, ''), uid, COALESCE(current_setting('app.user_name', true), ''),
            COALESCE(NULLIF(current_setting('app.pay_at', true), '')::timestamptz, now()));  -- app.pay_at задаёт только демо-заполнение
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS orders_payment_log ON orders;
CREATE TRIGGER orders_payment_log AFTER INSERT OR UPDATE OF paid ON orders
  FOR EACH ROW EXECUTE FUNCTION orders_payment_log();

-- прежние оплаты: одной строкой на заказ, без отметки о чеке
INSERT INTO payments (tenant_id, order_id, amount, method, at, legacy)
SELECT o.tenant_id, o.id, o.paid, COALESCE(o.pay_method, ''), o.created_at, true
  FROM orders o
 WHERE o.paid > 0 AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.tenant_id = o.tenant_id AND p.order_id = o.id);
