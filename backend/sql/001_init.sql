-- 001_init.sql — схема CRM для цветочных студий.
-- Запускается владельцем БД (crm_owner). Приложение подключается ролью crm_app,
-- на которую действует Row-Level Security: каждая студия (tenant) видит только свои строки.

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'crm_app') THEN
    RAISE EXCEPTION 'Роль crm_app не найдена: сначала выполните sql/000_roles.sql от имени администратора БД';
  END IF;
END $$;

CREATE FUNCTION app_tenant() RETURNS uuid
  LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

CREATE TABLE tenants (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name       text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  is_demo    boolean NOT NULL DEFAULT false,
  next_order int NOT NULL DEFAULT 1001,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX tenants_one_demo ON tenants (is_demo) WHERE is_demo;

CREATE TABLE users (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  email      text NOT NULL CHECK (email = lower(email) AND length(email) <= 200),
  name       text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  role       text NOT NULL CHECK (role IN ('manager', 'florist')),
  pw_hash    text NOT NULL,
  active     boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX users_email_uq ON users (email);

CREATE TABLE clients (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name       text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  phone      text NOT NULL DEFAULT '',
  note       text NOT NULL DEFAULT '',
  birthday   date,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX clients_phone_uq ON clients (tenant_id, phone) WHERE phone <> '';
CREATE INDEX clients_name_idx ON clients (tenant_id, lower(name));

CREATE TABLE orders (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  number     int  NOT NULL,
  client_id  uuid,
  name       text NOT NULL,
  phone      text NOT NULL,
  addr       text NOT NULL,
  due_date   date NOT NULL,
  due_time   time NOT NULL,
  items      text NOT NULL,
  pack       text NOT NULL DEFAULT '',
  card       text NOT NULL DEFAULT '',
  comment    text NOT NULL DEFAULT '',
  channel    text NOT NULL DEFAULT 'Телефон',
  pay        text NOT NULL DEFAULT 'Не оплачено' CHECK (pay IN ('Не оплачено', 'Предоплата', 'Оплачено')),
  price      int  NOT NULL DEFAULT 0 CHECK (price >= 0 AND price <= 100000000),
  status     text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'assembling', 'ready', 'delivery', 'done', 'cancelled')),
  rev        int  NOT NULL DEFAULT 1,
  sent_rev   int  NOT NULL DEFAULT 0,
  ack_rev    int  NOT NULL DEFAULT 0,
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, number),
  FOREIGN KEY (tenant_id, client_id) REFERENCES clients (tenant_id, id)
);
CREATE INDEX orders_due_idx ON orders (tenant_id, due_date, due_time);
CREATE INDEX orders_client_idx ON orders (tenant_id, client_id);

CREATE TABLE order_events (
  id         bigserial PRIMARY KEY,
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  order_id   uuid NOT NULL,
  at         timestamptz NOT NULL DEFAULT now(),
  actor_id   uuid,
  actor_name text NOT NULL DEFAULT '',
  kind       text NOT NULL,
  rev        int,
  text       text NOT NULL DEFAULT '',
  changes    jsonb NOT NULL DEFAULT '[]'::jsonb,
  FOREIGN KEY (tenant_id, order_id) REFERENCES orders (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX order_events_idx ON order_events (tenant_id, order_id, at);
CREATE INDEX order_events_at_idx ON order_events (tenant_id, at DESC);

CREATE TABLE stock_items (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name       text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  unit       text NOT NULL DEFAULT 'шт',
  qty        int  NOT NULL DEFAULT 0 CHECK (qty >= 0),
  min_qty    int  NOT NULL DEFAULT 0 CHECK (min_qty >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, name)
);

CREATE TABLE stock_moves (
  id         bigserial PRIMARY KEY,
  tenant_id  uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  item_id    uuid NOT NULL,
  delta      int  NOT NULL CHECK (delta <> 0),
  kind       text NOT NULL CHECK (kind IN ('receive', 'writeoff')),
  reason     text NOT NULL DEFAULT '',
  actor_id   uuid,
  actor_name text NOT NULL DEFAULT '',
  at         timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, item_id) REFERENCES stock_items (tenant_id, id) ON DELETE CASCADE
);
CREATE INDEX stock_moves_idx ON stock_moves (tenant_id, at DESC);

-- Row-Level Security: строка видна и пишется только если tenant_id совпадает с app.tenant_id сессии.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['users', 'clients', 'orders', 'order_events', 'stock_items', 'stock_moves'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO crm_app USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant())', t);
  END LOOP;
END $$;
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenants FOR ALL TO crm_app USING (id = app_tenant()) WITH CHECK (id = app_tenant());

GRANT SELECT, INSERT, UPDATE ON tenants, users, clients, orders, stock_items TO crm_app;
GRANT SELECT, INSERT ON order_events, stock_moves TO crm_app;
GRANT USAGE ON SEQUENCE order_events_id_seq, stock_moves_id_seq TO crm_app;
GRANT EXECUTE ON FUNCTION app_tenant() TO crm_app;

-- Функции без tenant-контекста (вход и регистрация): работают от владельца, который RLS не затрагивает.
CREATE FUNCTION auth_user_by_email(p_email text)
RETURNS TABLE (id uuid, tenant_id uuid, email text, name text, role text, pw_hash text, active boolean)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id, u.tenant_id, u.email, u.name, u.role, u.pw_hash, u.active FROM users u WHERE u.email = lower(p_email)
$$;

CREATE FUNCTION auth_demo_user(p_role text)
RETURNS TABLE (id uuid, tenant_id uuid, email text, name text, role text, active boolean)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.id, u.tenant_id, u.email, u.name, u.role, u.active
  FROM users u JOIN tenants t ON t.id = u.tenant_id
  WHERE t.is_demo AND u.role = p_role AND u.active ORDER BY u.created_at LIMIT 1
$$;

CREATE FUNCTION register_studio(p_studio text, p_email text, p_name text, p_pw_hash text, p_demo boolean DEFAULT false)
RETURNS TABLE (tenant_id uuid, user_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE t uuid; u uuid;
BEGIN
  INSERT INTO tenants (name, is_demo) VALUES (p_studio, p_demo) RETURNING id INTO t;
  INSERT INTO users (tenant_id, email, name, role, pw_hash) VALUES (t, lower(p_email), p_name, 'manager', p_pw_hash) RETURNING id INTO u;
  RETURN QUERY SELECT t, u;
END $$;

CREATE FUNCTION demo_tenant_id() RETURNS uuid
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT id FROM tenants WHERE is_demo LIMIT 1
$$;

REVOKE ALL ON FUNCTION auth_user_by_email(text), auth_demo_user(text), register_studio(text, text, text, text, boolean), demo_tenant_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_user_by_email(text), auth_demo_user(text), register_studio(text, text, text, text, boolean), demo_tenant_id() TO crm_app;
