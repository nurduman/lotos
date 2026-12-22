-- Скидки и бонусы постоянных клиентов; ссылка движений склада на заказ. Идемпотентно.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS cashback_pct numeric(4,1) NOT NULL DEFAULT 0;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS bonus_max_pct smallint NOT NULL DEFAULT 30;
ALTER TABLE clients ADD COLUMN IF NOT EXISTS discount_pct smallint NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS bonus_used int NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS bonus_accrued int NOT NULL DEFAULT 0;
ALTER TABLE stock_moves ADD COLUMN IF NOT EXISTS order_id uuid;
DO $$ BEGIN
  ALTER TABLE tenants ADD CONSTRAINT tenants_cashback_chk CHECK (cashback_pct >= 0 AND cashback_pct <= 30);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE tenants ADD CONSTRAINT tenants_bonus_max_chk CHECK (bonus_max_pct BETWEEN 0 AND 100);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE clients ADD CONSTRAINT clients_discount_chk CHECK (discount_pct BETWEEN 0 AND 50);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_bonus_chk CHECK (bonus_used >= 0 AND bonus_accrued >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS bonus_moves (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  client_id   uuid NOT NULL,
  order_id    uuid,
  delta       int  NOT NULL CHECK (delta <> 0 AND abs(delta) <= 100000000),
  kind        text NOT NULL CHECK (kind IN ('accrue', 'revoke', 'redeem', 'refund', 'manual')),
  note        text NOT NULL DEFAULT '' CHECK (length(note) <= 200),
  actor_id    uuid,
  actor_name  text NOT NULL DEFAULT '',
  at          timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, client_id) REFERENCES clients (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS bonus_moves_client_idx ON bonus_moves (tenant_id, client_id, at);
CREATE INDEX IF NOT EXISTS stock_moves_order_idx ON stock_moves (tenant_id, order_id) WHERE order_id IS NOT NULL;
ALTER TABLE bonus_moves ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON bonus_moves;
CREATE POLICY tenant_isolation ON bonus_moves FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON bonus_moves TO crm_app;

-- старые списания по заказам: «Заказ №N» → ссылка на заказ
UPDATE stock_moves m SET order_id = o.id FROM orders o
 WHERE m.order_id IS NULL AND m.tenant_id = o.tenant_id AND m.reason = 'Заказ №' || o.number;
