"""Изоляция студий на уровне БД: проверяется ролью приложения crm_app, в обход HTTP-слоя."""
import subprocess

from conftest import PGENV, reset_db

APP = ["runuser", "-u", "postgres", "--", "/usr/lib/postgresql/16/bin/psql", "-X", "-q", "-At", "-U", "crm_app", "-d", "crm_test"]


def sql(script: str) -> str:
    r = subprocess.run(APP, input=script, env=PGENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return r.stdout


def test_rls_isolation():
    reset_db()
    out = sql("""
SELECT tenant_id FROM register_studio('A'::text,'a@x.kz'::text,'A'::text,'h'::text) \\gset a_
SELECT tenant_id FROM register_studio('B'::text,'b@x.kz'::text,'B'::text,'h'::text) \\gset b_
\\echo NOCTX:
SELECT count(*) FROM users;
BEGIN; SELECT set_config('app.tenant_id', :'a_tenant_id', true) \\g /dev/null
INSERT INTO clients (tenant_id,name,phone) VALUES (:'a_tenant_id','A','+77000000001');
\\echo A_CLIENTS:
SELECT count(*) FROM clients;
\\echo CROSS_INSERT:
INSERT INTO clients (tenant_id,name) VALUES (:'b_tenant_id','Чужой');
ROLLBACK;
BEGIN; SELECT set_config('app.tenant_id', :'b_tenant_id', true) \\g /dev/null
\\echo B_CLIENTS:
SELECT count(*) FROM clients;
\\echo B_UPDATE_A:
UPDATE users SET name='hack' WHERE email='a@x.kz';
\\echo B_TENANTS:
SELECT count(*) FROM tenants;
COMMIT;
BEGIN; SELECT set_config('app.tenant_id', :'a_tenant_id', true) \\g /dev/null
\\echo A_NAME:
SELECT name FROM users;
COMMIT;
\\echo DELETE:
DELETE FROM orders;
\\echo DROPTENANT:
DELETE FROM tenants;
""")
    lines = out.splitlines()
    def after(tag): return lines[lines.index(tag + ":") + 1]
    assert after("NOCTX") == "0"
    assert after("A_CLIENTS") == "1"
    assert "row-level security" in after("CROSS_INSERT")
    assert after("B_CLIENTS") == "0"
    assert after("B_UPDATE_A") == "B_TENANTS:"  # UPDATE молча затронул 0 строк, ошибки нет
    assert after("A_NAME") == "A"  # данные студии A не изменились
    assert after("B_TENANTS") == "1"
    assert "permission denied" in after("DELETE")
    assert "permission denied" in after("DROPTENANT")


def test_cross_tenant_fk_blocked():
    """Заказ студии B не может сослаться на клиента студии A (составной внешний ключ)."""
    reset_db()
    out = sql("""
SELECT tenant_id FROM register_studio('A'::text,'a@x.kz'::text,'A'::text,'h'::text) \\gset a_
SELECT tenant_id FROM register_studio('B'::text,'b@x.kz'::text,'B'::text,'h'::text) \\gset b_
BEGIN; SELECT set_config('app.tenant_id', :'a_tenant_id', true) \\g /dev/null
INSERT INTO clients (tenant_id,name) VALUES (:'a_tenant_id','A') RETURNING id \\gset c_
COMMIT;
BEGIN; SELECT set_config('app.tenant_id', :'b_tenant_id', true) \\g /dev/null
\\echo FK:
INSERT INTO orders (tenant_id,number,client_id,name,phone,addr,due_date,due_time,items) VALUES (:'b_tenant_id',1,:'c_id','n','p','a','2030-01-01','10:00','i');
ROLLBACK;
""")
    lines = out.splitlines()
    assert "foreign key" in lines[lines.index("FK:") + 1]
