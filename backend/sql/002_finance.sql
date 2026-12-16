-- 002_finance.sql — роль «директор» (владелец/финансист) и финансовый модуль.
-- Все таблицы с tenant_id и RLS, как в 001_init.sql.

ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('manager', 'florist', 'director'));

-- Регистрация студии: владелец становится директором. Демо создаёт пользователей с нужной ролью.
DROP FUNCTION register_studio(text, text, text, text, boolean);
CREATE FUNCTION register_studio(p_studio text, p_email text, p_name text, p_pw_hash text, p_demo boolean DEFAULT false, p_role text DEFAULT 'director')
RETURNS TABLE (tenant_id uuid, user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE t uuid; u uuid;
BEGIN
  INSERT INTO tenants (name, is_demo) VALUES (p_studio, p_demo) RETURNING id INTO t;
  INSERT INTO users (tenant_id, email, name, role, pw_hash) VALUES (t, lower(p_email), p_name, p_role, p_pw_hash) RETURNING id INTO u;
  RETURN QUERY SELECT t, u;
END $$;
REVOKE ALL ON FUNCTION register_studio(text, text, text, text, boolean, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION register_studio(text, text, text, text, boolean, text) TO crm_app;

-- Операции: доходы и расходы (выручка по заказам считается из orders, сюда не дублируется)
CREATE TABLE fin_entries (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  kind       text NOT NULL CHECK (kind IN ('income', 'expense')),
  category   text NOT NULL CHECK (length(category) BETWEEN 1 AND 60),
  amount     bigint NOT NULL CHECK (amount > 0 AND amount <= 1000000000),
  day        date NOT NULL,
  account    text NOT NULL DEFAULT 'Наличные' CHECK (length(account) BETWEEN 1 AND 40),
  note       text NOT NULL DEFAULT '' CHECK (length(note) <= 300),
  source     text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'recurring', 'payroll', 'tax', 'stock')),
  ref_id     uuid,
  ref_month  date,
  actor_id   uuid,
  actor_name text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE INDEX fin_entries_day_idx ON fin_entries (tenant_id, day);
-- одно и то же начисление (аренда за месяц, выплата зарплаты) нельзя провести дважды
CREATE UNIQUE INDEX fin_entries_ref_uq ON fin_entries (tenant_id, source, ref_id, ref_month, category) WHERE ref_id IS NOT NULL AND source <> 'tax';

-- Постоянные платежи: аренда, коммунальные, связь…
CREATE TABLE fin_recurring (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name       text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  category   text NOT NULL,
  amount     bigint NOT NULL CHECK (amount > 0 AND amount <= 1000000000),
  pay_day    int  NOT NULL DEFAULT 1 CHECK (pay_day BETWEEN 1 AND 28),
  account    text NOT NULL DEFAULT 'Расчётный счёт',
  active     boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);

-- Сотрудники в ведомости (не обязательно имеют вход в систему)
CREATE TABLE fin_staff (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id    uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  user_id      uuid,
  name         text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  position     text NOT NULL DEFAULT '' CHECK (length(position) <= 60),
  salary       bigint NOT NULL DEFAULT 0 CHECK (salary >= 0 AND salary <= 100000000),
  percent      numeric(5,2) NOT NULL DEFAULT 0 CHECK (percent >= 0 AND percent <= 100),
  percent_base text NOT NULL DEFAULT 'all' CHECK (percent_base IN ('all', 'own')),
  active       boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, user_id) REFERENCES users (tenant_id, id)
);

-- Начисления зарплаты по месяцам
CREATE TABLE fin_payroll (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  month      date NOT NULL CHECK (extract(day FROM month) = 1),
  staff_id   uuid NOT NULL,
  name       text NOT NULL,
  position   text NOT NULL DEFAULT '',
  base       bigint NOT NULL DEFAULT 0,
  bonus      bigint NOT NULL DEFAULT 0,
  extra      bigint NOT NULL DEFAULT 0,
  penalty    bigint NOT NULL DEFAULT 0,
  gross      bigint NOT NULL DEFAULT 0,
  opv        bigint NOT NULL DEFAULT 0,
  vosms      bigint NOT NULL DEFAULT 0,
  ipn        bigint NOT NULL DEFAULT 0,
  net        bigint NOT NULL DEFAULT 0,
  opvr       bigint NOT NULL DEFAULT 0,
  so         bigint NOT NULL DEFAULT 0,
  oosms      bigint NOT NULL DEFAULT 0,
  note       text NOT NULL DEFAULT '' CHECK (length(note) <= 200),
  status     text NOT NULL DEFAULT 'accrued' CHECK (status IN ('accrued', 'paid')),
  paid_at    timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, month, staff_id),
  FOREIGN KEY (tenant_id, staff_id) REFERENCES fin_staff (tenant_id, id)
);

-- Налоговые настройки студии
CREATE TABLE fin_settings (
  tenant_id  uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
  data       jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['fin_entries', 'fin_recurring', 'fin_staff', 'fin_payroll', 'fin_settings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant())', t);
  END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON fin_entries, fin_payroll TO crm_app;
GRANT SELECT, INSERT, UPDATE ON fin_recurring, fin_staff, fin_settings TO crm_app;
CREATE INDEX orders_done_idx ON orders (tenant_id, due_date) WHERE status = 'done';
