-- 000_roles.sql — выполняется ОДИН раз администратором БД (суперпользователем) до миграций.
-- crm_app — роль приложения: не владелец таблиц, без BYPASSRLS, поэтому RLS на неё действует всегда.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'crm_app') THEN
    CREATE ROLE crm_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;
ALTER ROLE crm_app SET statement_timeout = '5s';
ALTER ROLE crm_app SET idle_in_transaction_session_timeout = '10s';
