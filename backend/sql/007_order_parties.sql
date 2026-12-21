-- 007_order_parties.sql — заказчик, получатель, способ получения и предоплата суммой.
-- Раньше в заказе было одно лицо («Клиент») с адресом и статус оплаты одним словом.
-- Теперь: name/phone — заказчик (кто платит и с кем договариваемся),
-- recipient_name/recipient_phone — получатель (пусто — получает сам заказчик),
-- delivery — доставка или самовывоз (адрес нужен только для доставки),
-- paid — сколько уже внесено, pay_method — как платили. Статус pay сервер выводит из price и paid.
ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS recipient_name  text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS recipient_phone text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS delivery        text NOT NULL DEFAULT 'delivery',
  ADD COLUMN IF NOT EXISTS paid            int  NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS pay_method      text NOT NULL DEFAULT '';

DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_delivery_chk CHECK (delivery IN ('delivery', 'pickup'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_paid_chk CHECK (paid >= 0);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Полностью оплаченные заказы: внесена вся сумма. Сумма предоплаты у старых заказов неизвестна — остаётся 0.
UPDATE orders SET paid = price WHERE pay = 'Оплачено' AND paid = 0 AND price > 0;
