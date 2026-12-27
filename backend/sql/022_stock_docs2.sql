-- Остатки этапа 3 (PRD-1, PRD-2). Идемпотентно.
-- 1) Дата документа поставщика (может быть раньше дня проведения); по ней же датируется расход «Закуп цветов».
-- 2) Отмена накладной директором: обратные движения склада, расход удаляется; шапка остаётся в журнале с отметкой.
-- 3) Горизонт резерва: NULL — все открытые заказы, N — только заказы на ближайшие N дней.
ALTER TABLE stock_docs ADD COLUMN IF NOT EXISTS doc_date date;
ALTER TABLE stock_docs ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
ALTER TABLE stock_docs ADD COLUMN IF NOT EXISTS cancelled_by text NOT NULL DEFAULT '';
ALTER TABLE stock_docs ADD COLUMN IF NOT EXISTS cancel_reason text NOT NULL DEFAULT '';
DO $$ BEGIN
  ALTER TABLE stock_docs ADD CONSTRAINT stock_docs_cancel_chk CHECK (length(cancelled_by) <= 80 AND length(cancel_reason) <= 200);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
GRANT UPDATE (cancelled_at, cancelled_by, cancel_reason) ON stock_docs TO crm_app;  -- остальное в документе задним числом не меняется

ALTER TABLE tenants ADD COLUMN IF NOT EXISTS reserve_days int;
DO $$ BEGIN
  ALTER TABLE tenants ADD CONSTRAINT tenants_reserve_days_chk CHECK (reserve_days IS NULL OR reserve_days BETWEEN 1 AND 60);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- отчёт «Потери»: списания за месяц
CREATE INDEX IF NOT EXISTS stock_moves_writeoff_idx ON stock_moves (tenant_id, at) WHERE kind = 'writeoff' AND order_id IS NULL;
