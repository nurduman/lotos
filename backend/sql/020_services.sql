-- Этап 4 (PRD-3, решение владельца 26.12: без себестоимости): справочник услуг студии с ценой.
-- Услуга в заказе (orders.svc = [{service_id, name, qty, price}]) входит в расчётную цену букета; цена фиксируется
-- при сохранении заказа — правка справочника не меняет старые заказы. Финансы, прибыль и налоги не меняются.
-- Идемпотентно.
CREATE TABLE IF NOT EXISTS services (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
  price       int  NOT NULL DEFAULT 0 CHECK (price >= 0 AND price <= 10000000),
  active      boolean NOT NULL DEFAULT true,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS services_name_uq ON services (tenant_id, lower(name));
ALTER TABLE services ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON services;
CREATE POLICY tenant_isolation ON services FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON services TO crm_app;
GRANT UPDATE (name, price, active) ON services TO crm_app;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS svc jsonb NOT NULL DEFAULT '[]'::jsonb;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_svc_chk CHECK (jsonb_typeof(svc) = 'array' AND jsonb_array_length(svc) <= 20);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
