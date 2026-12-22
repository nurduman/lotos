-- Склад: цветы (из них считается цена букета) и материалы (упаковка, лента, коробки — списываются, в цену не входят).
-- Заказ: «Услуги» — текстом, что делали по заказу (доставка за город, оформление, подпись открытки).
ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'flower';
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_kind_chk CHECK (kind IN ('flower', 'material'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
-- уже заведённые позиции: «упаковочные» единицы или названия — материалы (зелень в ветках остаётся цветами)
UPDATE stock_items SET kind = 'material'
 WHERE kind = 'flower' AND (unit IN ('м', 'рул', 'уп', 'лист', 'пач', 'кг') OR name ~* '(бумаг|лент|плён|плен|коробк|корзин|упаков|открытк|фетр|сетк|оазис|шляпн|пакет)');

ALTER TABLE orders ADD COLUMN IF NOT EXISTS services text NOT NULL DEFAULT '';
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_services_len CHECK (length(services) <= 200);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
