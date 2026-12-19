-- 003_metrics.sql — замеры для продуктовых экспериментов (цикл Build → Measure → Learn).
-- Не храним содержимое заказов: только названия полей, метки и служебные идентификаторы.

-- Флаги функций студии: {"parse_v2": true, ...}. Пусто — значения по умолчанию из кода.
ALTER TABLE tenants ADD COLUMN features jsonb NOT NULL DEFAULT '{}'::jsonb;

-- Журнал продуктовых событий (интерфейс и сервер)
CREATE TABLE product_events (
  id         bigserial PRIMARY KEY,
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id    uuid,
  name       text NOT NULL CHECK (name ~ '^[a-z_]{3,40}$'),
  props      jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX product_events_name_idx ON product_events (name, created_at);
CREATE INDEX product_events_tenant_idx ON product_events (tenant_id, created_at);

-- Журнал разбора сообщений: что нашёл разбор и что менеджер сохранил без изменений.
-- digests — HMAC значений полей для сравнения при сохранении; стираются сразу после сравнения
-- (или через сутки, если заказ так и не сохранили).
CREATE TABLE parse_log (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id    uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  version    text NOT NULL DEFAULT 'v1',
  tags       jsonb NOT NULL,
  missing    jsonb NOT NULL DEFAULT '[]'::jsonb,
  digests    jsonb,
  order_id   uuid REFERENCES orders(id) ON DELETE SET NULL,
  saved_at   timestamptz,
  kept       jsonb,
  changed    jsonb
);
CREATE INDEX parse_log_tenant_idx ON parse_log (tenant_id, created_at);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['product_events', 'parse_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant())', t);
  END LOOP;
END $$;

GRANT SELECT, INSERT ON product_events TO crm_app;
GRANT USAGE ON SEQUENCE product_events_id_seq TO crm_app;
GRANT SELECT, INSERT, UPDATE ON parse_log TO crm_app;
