"""Перед миграциями: пробует создать роль crm_app, если её нет. Не падает: при неудаче печатает понятную инструкцию."""
import os, sys

url = os.environ.get("MIGRATE_DATABASE_URL", "")
pw = os.environ.get("APP_DB_PASSWORD", "")
if not url or not pw:
    print("bootstrap: пропускаю (нет MIGRATE_DATABASE_URL или APP_DB_PASSWORD)")
    sys.exit(0)
try:
    import psycopg2
    conn = psycopg2.connect(url)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname='crm_app'")
    if not cur.fetchone():
        cur.execute("CREATE ROLE crm_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE")
    cur.execute("SELECT set_config('app.pw', %s, false)", (pw,))
    cur.execute("DO $$ BEGIN EXECUTE format('ALTER ROLE crm_app PASSWORD %L', current_setting('app.pw')); END $$")
    cur.execute("ALTER ROLE crm_app SET statement_timeout = '5s'")
    cur.execute("ALTER ROLE crm_app SET idle_in_transaction_session_timeout = '10s'")
    print("bootstrap: роль crm_app готова")
except Exception as e:  # noqa
    print("bootstrap: НЕ УДАЛОСЬ создать роль crm_app автоматически:", e)
    print("Выполните вручную от имени администратора БД файл backend/sql/000_roles.sql и ALTER ROLE crm_app PASSWORD '...';")
