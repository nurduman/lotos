-- 009_integrations.sql — загрузка заказов из площадок (первая — Kaspi Магазин).
-- Токен площадки хранится зашифрованным (AES-GCM, ключ из секрета приложения) и никогда не отдаётся на экран.
-- orders.ext_source/ext_id — откуда пришёл заказ и его номер там: один заказ площадки создаётся в студии один раз.
CREATE TABLE IF NOT EXISTS integrations (
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  kind       text NOT NULL CHECK (kind IN ('kaspi')),
  token_enc  text NOT NULL,
  token_tail text NOT NULL DEFAULT '',
  enabled    boolean NOT NULL DEFAULT true,
  last_sync  timestamptz,
  last_ok    timestamptz,
  last_error text NOT NULL DEFAULT '',
  imported   int NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, kind)
);
ALTER TABLE integrations ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  CREATE POLICY tenant_isolation ON integrations FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON integrations TO crm_app;

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS ext_source text,
  ADD COLUMN IF NOT EXISTS ext_id     text;
CREATE UNIQUE INDEX IF NOT EXISTS orders_ext_uq ON orders (tenant_id, ext_source, ext_id) WHERE ext_id IS NOT NULL;
