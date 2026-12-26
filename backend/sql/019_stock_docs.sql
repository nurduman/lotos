-- Этап 3 (PRD-1, PRD-2): накладная с закупочной и продажной ценой, акт списания, резерв, минус по складу.
-- 1) stock_docs — шапка накладной или акта: номер, поставщик, итог, сумма по документу, кто провёл. idem — ключ повтора:
--    двойной клик или обрыв связи не проводят документ дважды.
-- 2) stock_moves.doc_id и unit_cost — строка документа и закупочная цена за единицу (целые ₸).
-- 3) stock_items.last_cost — последняя закупочная цена позиции (для будущей себестоимости и суммы потерь).
-- 4) tenants.allow_negative_stock — «Разрешить минус по складу» (по умолчанию выключено); остаток может уйти в минус,
--    только если студия это включила, проверка — в приложении; ограничение в базе — защита от явно ошибочных чисел.
-- Идемпотентно.
CREATE TABLE IF NOT EXISTS stock_docs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  kind        text NOT NULL CHECK (kind IN ('receipt', 'writeoff')),
  number      text NOT NULL DEFAULT '' CHECK (length(number) <= 40),
  supplier    text NOT NULL DEFAULT '' CHECK (length(supplier) <= 80),
  reason      text NOT NULL DEFAULT '' CHECK (length(reason) <= 100),
  note        text NOT NULL DEFAULT '' CHECK (length(note) <= 200),
  lines       int  NOT NULL CHECK (lines BETWEEN 1 AND 300),
  total       bigint NOT NULL DEFAULT 0 CHECK (total >= 0 AND total <= 1000000000),
  doc_total   bigint CHECK (doc_total >= 0 AND doc_total <= 1000000000),
  account     text NOT NULL DEFAULT '' CHECK (length(account) <= 40),
  branch_id   uuid,
  idem        text CHECK (length(idem) BETWEEN 8 AND 64),
  actor_id    uuid,
  actor_name  text NOT NULL DEFAULT '',
  at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS stock_docs_idem_uq ON stock_docs (tenant_id, idem) WHERE idem IS NOT NULL;
CREATE INDEX IF NOT EXISTS stock_docs_at_idx ON stock_docs (tenant_id, at DESC);
ALTER TABLE stock_docs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stock_docs;
CREATE POLICY tenant_isolation ON stock_docs FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant());
GRANT SELECT, INSERT ON stock_docs TO crm_app;

ALTER TABLE stock_moves ADD COLUMN IF NOT EXISTS doc_id uuid;
ALTER TABLE stock_moves ADD COLUMN IF NOT EXISTS unit_cost int;
DO $$ BEGIN
  ALTER TABLE stock_moves ADD CONSTRAINT stock_moves_cost_chk CHECK (unit_cost IS NULL OR (unit_cost >= 0 AND unit_cost <= 10000000));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS stock_moves_doc_idx ON stock_moves (tenant_id, doc_id) WHERE doc_id IS NOT NULL;

ALTER TABLE stock_items ADD COLUMN IF NOT EXISTS last_cost int NOT NULL DEFAULT 0;
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_last_cost_chk CHECK (last_cost >= 0 AND last_cost <= 10000000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
ALTER TABLE stock_items DROP CONSTRAINT IF EXISTS stock_items_qty_check;
DO $$ BEGIN
  ALTER TABLE stock_items ADD CONSTRAINT stock_items_qty_range CHECK (qty >= -1000000 AND qty <= 100000000);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE tenants ADD COLUMN IF NOT EXISTS allow_negative_stock boolean NOT NULL DEFAULT false;

-- резерв: открытые заказы, цветы которых ещё не списаны
CREATE INDEX IF NOT EXISTS orders_reserve_idx ON orders (tenant_id) WHERE status IN ('new', 'assembling') AND NOT stock_done;
