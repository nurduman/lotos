-- 011_profiles.sql — профили: получатели заказчика и важные даты с напоминаниями.
-- recipients — люди, которым заказчик дарит букеты («Мама», «Жена»); принадлежат заказчику (clients).
--   Один получатель на заказчика: по телефону, а без телефона — по имени. Заказ ссылается на получателя (orders.recipient_id).
-- client_dates — повторяющиеся каждый год даты (день рождения, годовщина): из них список «Скоро праздники».
--   done_year — год, в котором менеджер уже связался с заказчиком по этой дате (в этом году больше не напоминаем).
CREATE TABLE IF NOT EXISTS recipients (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  client_id  uuid NOT NULL,
  name       text NOT NULL DEFAULT '' CHECK (length(name) <= 120),
  phone      text NOT NULL DEFAULT '',
  note       text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, client_id) REFERENCES clients (tenant_id, id) ON DELETE CASCADE,
  CHECK (name <> '' OR phone <> '')
);
CREATE UNIQUE INDEX IF NOT EXISTS recipients_phone_uq ON recipients (tenant_id, client_id, phone) WHERE phone <> '';
CREATE UNIQUE INDEX IF NOT EXISTS recipients_name_uq ON recipients (tenant_id, client_id, lower(name)) WHERE phone = '';

CREATE TABLE IF NOT EXISTS client_dates (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  client_id    uuid NOT NULL,
  recipient_id uuid,
  title        text NOT NULL CHECK (length(title) BETWEEN 1 AND 80),
  month        smallint NOT NULL CHECK (month BETWEEN 1 AND 12),
  day          smallint NOT NULL CHECK (day BETWEEN 1 AND 31),
  year         smallint CHECK (year BETWEEN 1900 AND 2100),
  remind_days  smallint NOT NULL DEFAULT 3 CHECK (remind_days BETWEEN 0 AND 30),
  done_year    smallint,
  created_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, client_id) REFERENCES clients (tenant_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, recipient_id) REFERENCES recipients (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS client_dates_idx ON client_dates (tenant_id, month, day);
CREATE INDEX IF NOT EXISTS client_dates_client_idx ON client_dates (tenant_id, client_id);

ALTER TABLE orders ADD COLUMN IF NOT EXISTS recipient_id uuid;
DO $$ BEGIN
  ALTER TABLE orders ADD CONSTRAINT orders_recipient_fk FOREIGN KEY (tenant_id, recipient_id) REFERENCES recipients (tenant_id, id);
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS orders_recipient_idx ON orders (tenant_id, recipient_id);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['recipients', 'client_dates'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    BEGIN
      EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant())', t);
    EXCEPTION WHEN duplicate_object THEN NULL; END;
  END LOOP;
END $$;
GRANT SELECT, INSERT, UPDATE ON recipients TO crm_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON client_dates TO crm_app;

-- Перенос: получатели из прошлых заказов и дни рождения заказчиков.
INSERT INTO recipients (tenant_id, client_id, name, phone)
SELECT DISTINCT ON (o.tenant_id, o.client_id, o.recipient_phone) o.tenant_id, o.client_id, o.recipient_name, o.recipient_phone
  FROM orders o WHERE o.client_id IS NOT NULL AND o.recipient_phone <> ''
 ORDER BY o.tenant_id, o.client_id, o.recipient_phone, o.created_at DESC
ON CONFLICT DO NOTHING;
INSERT INTO recipients (tenant_id, client_id, name, phone)
SELECT DISTINCT ON (o.tenant_id, o.client_id, lower(o.recipient_name)) o.tenant_id, o.client_id, o.recipient_name, ''
  FROM orders o WHERE o.client_id IS NOT NULL AND o.recipient_phone = '' AND o.recipient_name <> ''
 ORDER BY o.tenant_id, o.client_id, lower(o.recipient_name), o.created_at DESC
ON CONFLICT DO NOTHING;
UPDATE orders o SET recipient_id = r.id FROM recipients r
 WHERE o.recipient_id IS NULL AND r.tenant_id = o.tenant_id AND r.client_id = o.client_id
   AND ((o.recipient_phone <> '' AND r.phone = o.recipient_phone)
     OR (o.recipient_phone = '' AND o.recipient_name <> '' AND r.phone = '' AND lower(r.name) = lower(o.recipient_name)));
INSERT INTO client_dates (tenant_id, client_id, title, month, day, year)
SELECT c.tenant_id, c.id, 'День рождения', extract(month FROM c.birthday)::smallint, extract(day FROM c.birthday)::smallint,
       extract(year FROM c.birthday)::smallint
  FROM clients c
 WHERE c.birthday IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM client_dates d WHERE d.tenant_id = c.tenant_id AND d.client_id = c.id AND d.recipient_id IS NULL AND d.title = 'День рождения');
