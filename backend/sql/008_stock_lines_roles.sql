-- 008_stock_lines_roles.sql
-- 1) Свой список каналов заказа у студии (NULL — список по умолчанию из кода).
-- 2) Совмещение ролей: менеджер или директор может одновременно собирать букеты (also_florist).
-- 3) Цена продажи позиции склада (тенге за единицу) — из неё считается сумма букета.
-- 4) Состав заказа из склада: lines = [{item_id, name, unit, qty, price}], цены фиксируются на момент сохранения;
--    stock_done — цветы уже списаны со склада при «Букет собран» (повторно не списываются).
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS channels text[];
ALTER TABLE users ADD COLUMN IF NOT EXISTS also_florist boolean NOT NULL DEFAULT false;
ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS price int NOT NULL DEFAULT 0;
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_price_chk CHECK (price >= 0 AND price <= 10000000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS lines      jsonb   NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS stock_done boolean NOT NULL DEFAULT false;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_lines_chk CHECK (jsonb_typeof(lines) = 'array' AND jsonb_array_length(lines) <= 30);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE tenants ADD CONSTRAINT tenants_channels_chk CHECK (channels IS NULL OR cardinality(channels) <= 30);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
