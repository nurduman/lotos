-- 010_address.sql
-- Структурированный адрес доставки: части адреса (город, улица, дом, подъезд, этаж, квартира, домофон, тип здания).
-- Строка orders.addr остаётся: её собирает сервер из частей, по ней работают поиск, дубли, курьер и WhatsApp.
-- tenants.city — город студии по умолчанию (для подсказок адреса).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS addr_parts jsonb NOT NULL DEFAULT '{}'::jsonb;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_addr_parts_chk CHECK (jsonb_typeof(addr_parts) = 'object' AND length(addr_parts::text) <= 1000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS city text NOT NULL DEFAULT 'Алматы';
DO $$ BEGIN
  ALTER TABLE tenants ADD CONSTRAINT tenants_city_chk CHECK (length(city) BETWEEN 1 AND 40);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
