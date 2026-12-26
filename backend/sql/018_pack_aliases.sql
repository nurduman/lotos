-- Отзыв флориста 26.12: упаковка — уровнем с ценой (входит в расчётную цену букета), а не текстом;
-- у позиции склада — другие названия для поиска (гвоздика / диантус / carnation).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS pack_price int NOT NULL DEFAULT 0;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_pack_price_chk CHECK (pack_price BETWEEN 0 AND 1000000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS aliases text NOT NULL DEFAULT '';
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_aliases_len CHECK (length(aliases) <= 200);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
