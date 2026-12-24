-- Фото готового букета: сам файл — на диске сервера (PHOTO_DIR, том с ночной копией), здесь — запись о нём. Идемпотентно.
CREATE TABLE IF NOT EXISTS order_photos (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  order_id    uuid NOT NULL,
  size        int  NOT NULL CHECK (size > 0 AND size <= 2000000),
  author_id   uuid,
  author_name text NOT NULL DEFAULT '',
  at          timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, order_id) REFERENCES orders (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS order_photos_order_idx ON order_photos (tenant_id, order_id, at);
ALTER TABLE order_photos ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON order_photos;
CREATE POLICY tenant_isolation ON order_photos FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT, DELETE ON order_photos TO crm_app;
