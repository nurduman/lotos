-- Генерация объёма в ЛОКАЛЬНОЙ базе crm_test для студии :tid (запуск от crm_owner).
-- :n — число заказов. Клиентов n/5, событий ~3 на заказ, операций 8 в день, движений склада 15 в день.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO clients (tenant_id, name, phone, note)
SELECT :'tid', 'Клиент ' || g, '+7700' || lpad((g + 1000000)::text, 7, '0'), CASE WHEN g % 7 = 0 THEN 'постоянный' ELSE '' END
FROM generate_series(1, :n / 5) g;

CREATE TEMP TABLE cl AS SELECT id, row_number() OVER () AS rn, name, phone FROM clients WHERE tenant_id = :'tid';

INSERT INTO orders (tenant_id, number, client_id, name, phone, addr, due_date, due_time, items, pack, card, comment, channel, pay, price, status, rev, sent_rev, ack_rev, created_at)
SELECT :'tid', 100000 + g, cl.id, cl.name, cl.phone, 'ул. Абая ' || (g % 300) || ', кв. ' || (g % 90),
       (current_date - 730 + (g * 760 / :n))::date, make_time(8 + g % 13, (g * 7) % 60, 0),
       (ARRAY['Розы красные, 15 шт.','Пионы, 9 шт.','Тюльпаны, 25 шт.','Хризантемы, 7 шт.','Альстромерии, 11 шт.'])[1 + g % 5],
       (ARRAY['Крафт','Плёнка','Коробка',''])[1 + g % 4], CASE WHEN g % 3 = 0 THEN 'С днём рождения!' ELSE '' END, '',
       (ARRAY['Instagram','WhatsApp','Telegram','Телефон','Kaspi','Flowwow','Магазин'])[1 + g % 7],
       (ARRAY['Оплачено','Оплачено','Предоплата','Не оплачено'])[1 + g % 4], 8000 + (g % 40) * 1000,
       CASE WHEN (current_date - 730 + (g * 760 / :n)) < current_date THEN (CASE WHEN g % 25 = 0 THEN 'cancelled' ELSE 'done' END)
            ELSE (ARRAY['new','assembling','ready','delivery'])[1 + g % 4] END,
       2, 2, 2, now() - make_interval(days => 730 - (g * 760 / :n))
FROM generate_series(1, :n) g JOIN cl ON cl.rn = 1 + (g % (:n / 5));

INSERT INTO order_events (tenant_id, order_id, at, actor_name, kind, rev, text, changes)
SELECT o.tenant_id, o.id, o.created_at + make_interval(mins => k * 30), 'Менеджер',
       (ARRAY['created','send','edit'])[k], k, 'событие', CASE WHEN k = 3 THEN '[{"field":"comment","label":"Комментарий","old":"","new":"x"}]'::jsonb ELSE '[]'::jsonb END
FROM orders o CROSS JOIN generate_series(1, 3) k WHERE o.tenant_id = :'tid';

INSERT INTO fin_entries (tenant_id, kind, category, amount, day, account, note, source)
SELECT :'tid', CASE WHEN g % 8 = 0 THEN 'income' ELSE 'expense' END,
       (ARRAY['Аренда','Закуп цветов','Упаковка и материалы','Реклама','Доставка','Прочее'])[1 + g % 6], 1000 + (g % 50) * 700,
       current_date - 730 + g / 8, 'Наличные', 'операция ' || g, 'manual'
FROM generate_series(1, 730 * 8) g;

INSERT INTO stock_items (tenant_id, name, unit, qty, min_qty)
SELECT :'tid', 'Позиция ' || g, 'шт', 1000000, 10 FROM generate_series(1, 40) g;
INSERT INTO stock_moves (tenant_id, item_id, delta, kind, reason, actor_name, at)
SELECT :'tid', s.id, CASE WHEN g % 3 = 0 THEN 50 ELSE -5 END, CASE WHEN g % 3 = 0 THEN 'receive' ELSE 'writeoff' END, 'движение', 'Флорист',
       now() - make_interval(hours => g)
FROM generate_series(1, 730 * 15) g JOIN LATERAL (SELECT id FROM stock_items WHERE tenant_id = :'tid' ORDER BY id OFFSET (g % 40) LIMIT 1) s ON true;

UPDATE tenants SET next_order = 100000 + :n + 1 WHERE id = :'tid';
COMMIT;
ANALYZE;
