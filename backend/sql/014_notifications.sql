-- Уведомления: до какого момента пользователь просмотрел ленту и какую версию «Что нового» видел.
-- NULL в notif_seen_at — ещё не открывал ленту: непрочитанными считаются события за последние сутки.
ALTER TABLE users ADD COLUMN IF NOT EXISTS notif_seen_at timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS whatsnew_seen text NOT NULL DEFAULT '';
-- лента берёт ручные движения склада (без заказа) за последние две недели
CREATE INDEX IF NOT EXISTS stock_moves_manual_idx ON stock_moves (tenant_id, at DESC) WHERE order_id IS NULL;
