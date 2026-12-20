"""Замеры для продуктовых экспериментов: флаги, события, журнал разбора, базовые метрики."""
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import date, timedelta

import pytest

from conftest import PGENV, pg
from app.domain import experiments as ex
from tests.test_api import Client

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def owner(sql: str) -> str:
    r = pg(["-U", "crm_owner", "-d", "crm_test", "-At", "-c", sql])
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


# ---------------- чистые функции ----------------
def test_features_defaults_groups_and_overrides():
    tid = str(uuid.uuid4())
    f = ex.features(tid, {})
    assert f["parse_v2"] is False and f["form_draft"] is False
    assert f["onboarding"] in ex.EXPERIMENTS["onboarding"]
    assert ex.features(tid, None)["onboarding"] == f["onboarding"]  # группа стабильна
    other = "checklist" if f["onboarding"] == "control" else "control"
    assert ex.features(tid, {"onboarding": other, "parse_v2": True}) | {} == {**f, "onboarding": other, "parse_v2": True}
    assert ex.features(tid, {"onboarding": "мусор"})["onboarding"] == f["onboarding"]
    groups = {ex.group("onboarding", str(uuid.uuid4())) for _ in range(200)}
    assert groups == {"control", "checklist"}  # обе группы встречаются


def test_clean_event_whitelist():
    fid = str(uuid.uuid4())
    assert ex.clean_event("form_started", {"form_id": fid, "form": "new", "via": "paste"}) == {"form_id": fid, "form": "new", "via": "paste"}
    assert ex.clean_event("onboarding_hidden", {"steps_done": 2}) == {"steps_done": 2}
    for name, props in [("order_saved", {}), ("form_started", {"form": "other"}), ("form_started", {"text": "Абая 10"}),
                        ("form_started", {"form_id": "x" * 100}), ("onboarding_hidden", {"steps_done": True}), ("form_started", [1])]:
        with pytest.raises(ex.BadEvent):
            ex.clean_event(name, props)
    assert ex.form_id("<script>") is None and ex.form_id(fid) == fid


def test_digests_compare_without_storing_values():
    found = {"addr": "ул. Абая 10", "phone": "+77075551122", "due_time": "18:00"}
    d = ex.digests("secret", found)
    assert all("Абая" not in v and len(v) == 32 for v in d.values())
    kept, changed = ex.compare(d, {"addr": "ул.  абая 10 ", "phone": "8 707 555 11 22", "due_time": "16:00"}, "secret")
    assert kept == ["addr", "phone"] and changed == ["due_time"]
    assert ex.compare(d, found, "другой секрет")[0] == []


def test_parse_eval_reports_baseline():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "..", "scripts", "parse_eval.py"), "-v"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "Точность по полям" in r.stdout and "Ворота релиза" in r.stdout


# ---------------- API ----------------
@pytest.fixture(scope="module")
def mgr(server):
    c = Client(server)
    c.token = c.post("/api/auth/demo", {"role": "manager"}, expect=200).json()["token"]
    return c


def test_me_and_login_expose_features(server, mgr):
    t = mgr.get("/api/me", expect=200).json()["tenant"]
    assert set(t["features"]) == {"parse_v2", "form_draft", "onboarding"}
    r = Client(server).post("/api/auth/demo", {"role": "florist"}, expect=200).json()
    assert r["tenant"]["features"] == t["features"]


def test_track_whitelist(server, mgr):
    fid = str(uuid.uuid4())
    mgr.post("/api/track", {"name": "form_started", "props": {"form_id": fid, "form": "new", "via": "typing"}}, expect=200)
    assert owner(f"SELECT count(*) FROM product_events WHERE name = 'form_started' AND props->>'form_id' = '{fid}'") == "1"
    mgr.post("/api/track", {"name": "order_saved", "props": {}}, expect=422)  # серверные события из интерфейса не принимаем
    mgr.post("/api/track", {"name": "form_started", "props": {"addr": "Абая 10"}}, expect=422)
    Client(server).post("/api/track", {"name": "form_started"}, expect=401)


def test_parse_log_links_order_and_counts_changes(server, mgr):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    msg = "Нужны 7 белых роз на завтра к 15:00, ул. Сейфуллина 8, кв. 3. Открытка «Спасибо» +7 701 555 44 33"
    p = mgr.post("/api/orders/parse", {"message": msg, "client": "Метрика Т."}, expect=200).json()
    pid = p["parse_id"]
    row = json.loads(owner(f"SELECT json_build_object('tags', tags, 'digests', digests, 'order_id', order_id, 'version', version) FROM parse_log WHERE id = '{pid}'"))
    assert row["order_id"] is None and row["version"] == "v1" and set(row["digests"]) == set(p["fields"])
    assert "Сейфуллина" not in json.dumps(row, ensure_ascii=False)  # в журнале нет значений полей
    fid = str(uuid.uuid4())
    body = {**p["fields"], "due_date": tomorrow, "due_time": "16:00", "form_id": fid, "parse_id": pid, "price": "9000"}
    o = mgr.post("/api/orders", body, expect=201).json()["order"]
    row = json.loads(owner(f"SELECT json_build_object('order_id', order_id, 'kept', kept, 'changed', changed, 'digests', digests) FROM parse_log WHERE id = '{pid}'"))
    assert row["order_id"] == o["id"] and row["digests"] is None
    assert row["changed"] == ["due_time"] and "addr" in row["kept"] and "phone" in row["kept"]
    ev = json.loads(owner(f"SELECT props FROM product_events WHERE name = 'order_saved' AND props->>'form_id' = '{fid}'"))
    assert ev["parse_id"] == pid and ev["changed"] == 1
    # повторное использование parse_id не перезаписывает связь
    body2 = {**body, "due_time": "17:30", "addr": "ул. Сейфуллина 8, кв. 99", "confirm_duplicate": True}
    o2 = mgr.post("/api/orders", body2, expect=201).json()["order"]
    assert owner(f"SELECT order_id FROM parse_log WHERE id = '{pid}'") == o["id"] != o2["id"]
    # правка после сохранения — событие с названиями полей
    mgr.patch(f"/api/orders/{o['id']}", {"due_time": "18:00", "form_id": fid}, expect=200)
    ev = json.loads(owner(f"SELECT props FROM product_events WHERE name = 'order_edited' AND props->>'order_id' = '{o['id']}'"))
    assert ev["fields"] == ["due_time"] and ev["form_id"] == fid


def test_parse_v2_flag_marks_version(server, mgr):
    tid = owner("SELECT id FROM tenants WHERE is_demo")
    owner(f"""UPDATE tenants SET features = '{{"parse_v2": true}}' WHERE id = '{tid}'""")
    try:
        assert mgr.get("/api/me").json()["tenant"]["features"]["parse_v2"] is True
        pid = mgr.post("/api/orders/parse", {"message": "5 роз завтра к 12:00"}, expect=200).json()["parse_id"]
        assert owner(f"SELECT version FROM parse_log WHERE id = '{pid}'") == "v2"
    finally:
        owner(f"UPDATE tenants SET features = '{{}}' WHERE id = '{tid}'")


def test_register_logs_group_and_metrics_script(server, mgr):
    email = f"m{uuid.uuid4().hex[:8]}@studio.kz"
    r = Client(server).post("/api/auth/register", {"studio": "Метрики", "name": "Влад", "email": email, "password": "Metrics2026"}, expect=201).json()
    grp = r["tenant"]["features"]["onboarding"]
    assert owner(f"SELECT props->>'onboarding' FROM product_events e JOIN users u ON u.id = e.user_id WHERE e.name = 'studio_registered' AND u.email = '{email}'") == grp
    # события другой студии не видны роли приложения (RLS)
    me = Client(server, r["token"])
    me.post("/api/track", {"name": "onboarding_step_done", "props": {"step": "team"}}, expect=200)
    tid = owner(f"SELECT tenant_id FROM users WHERE email = '{email}'")
    app = subprocess.run(["runuser", "-u", "postgres", "--", "/usr/lib/postgresql/16/bin/psql", "-X", "-q", "-At", "-U", "crm_app", "-d", "crm_test"],
                         input=f"BEGIN; SELECT set_config('app.tenant_id', '{tid}', true) \\g /dev/null\nSELECT count(DISTINCT tenant_id) FROM product_events;\nSELECT count(*) FROM parse_log;\nCOMMIT;",
                         env=PGENV, capture_output=True, text=True)
    assert app.stdout.split() == ["1", "0"], app.stdout + app.stderr
    # скрипт метрик считает по реальным студиям и не падает
    dsn = "postgresql://crm_owner@/crm_test?host=/tmp/pg&port=54329"
    out = subprocess.run([sys.executable, os.path.join(ROOT, "..", "scripts", "metrics.py"), "--dsn", dsn, "--days", "3"],
                         capture_output=True, text=True, env=PGENV)
    assert out.returncode == 0, out.stderr
    m = re.search(rf"группа {grp}: студий (\d+)", out.stdout)
    assert m and int(m.group(1)) >= 1, out.stdout
    js = subprocess.run([sys.executable, os.path.join(ROOT, "..", "scripts", "metrics.py"), "--dsn", dsn, "--days", "3", "--json"],
                        capture_output=True, text=True, env=PGENV)
    assert js.returncode == 0 and "e1_parse" in json.loads(js.stdout)
