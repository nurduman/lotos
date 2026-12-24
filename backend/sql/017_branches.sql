-- Несколько точек студии. Пока точек нет, всё работает как раньше (branch_id = NULL).
-- Когда директор добавляет вторую точку, создаются обе, и все прежние заказы и склад относятся к первой (основной).
-- Новые заказы и позиции склада без указанной точки попадают в основную: это делает триггер, поэтому Kaspi и любой другой путь
-- тоже получат точку. Идемпотентно.
CREATE TABLE IF NOT EXISTS branches (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
  addr        text NOT NULL DEFAULT '' CHECK (length(addr) <= 200),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),  -- не now(): основная и вторая точка создаются в одной транзакции
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS branches_name_uq ON branches (tenant_id, lower(name));
ALTER TABLE branches ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON branches;
CREATE POLICY tenant_isolation ON branches FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON branches TO crm_app;
GRANT UPDATE (name, addr) ON branches TO crm_app;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS branch_id uuid;
ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS branch_id uuid;
ALTER TABLE users ADD COLUMN IF NOT EXISTS branch_id uuid;  -- NULL — сотрудник работает со всеми точками
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_branch_fk FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_branch_fk FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE users ADD CONSTRAINT users_branch_fk FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS orders_branch_due_idx ON orders (tenant_id, branch_id, due_date) WHERE branch_id IS NOT NULL;

CREATE OR REPLACE FUNCTION default_branch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.branch_id IS NULL THEN
    NEW.branch_id := (SELECT b.id FROM branches b WHERE b.tenant_id = NEW.tenant_id ORDER BY b.created_at, b.id LIMIT 1);
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS orders_default_branch ON orders;
CREATE TRIGGER orders_default_branch BEFORE INSERT ON orders FOR EACH ROW EXECUTE FUNCTION default_branch();
DROP TRIGGER IF EXISTS stock_items_default_branch ON stock_items;
CREATE TRIGGER stock_items_default_branch BEFORE INSERT ON stock_items FOR EACH ROW EXECUTE FUNCTION default_branch();

-- одна и та же позиция («Роза красная») может лежать на складе каждой точки
ALTER TABLE stock_items DROP CONSTRAINT IF EXISTS stock_items_tenant_id_name_key;
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_branch_name_key UNIQUE NULLS NOT DISTINCT (tenant_id, branch_id, name);
EXCEPTION WHEN duplicate_object OR duplicate_table THEN NULL; END $$;

-- у каждой точки своя касса: сверка дня — по точке (пока точек нет, branch_id = NULL, как раньше)
ALTER TABLE cash_closings ADD COLUMN IF NOT EXISTS branch_id uuid;
ALTER TABLE cash_closings DROP CONSTRAINT IF EXISTS cash_closings_pkey;
DO $$ BEGIN
  ALTER TABLE cash_closings ADD CONSTRAINT cash_closings_branch_day_key UNIQUE NULLS NOT DISTINCT (tenant_id, branch_id, day);
EXCEPTION WHEN duplicate_object OR duplicate_table THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE cash_closings ADD CONSTRAINT cash_closings_branch_fk FOREIGN KEY (tenant_id, branch_id) REFERENCES branches (tenant_id, id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
