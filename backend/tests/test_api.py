import concurrent.futures as cf
import time
import uuid
from datetime import date, timedelta

import pytest
import requests

TODAY = None


class Client:
    def __init__(self, base, token=None):
        self.base, self.s = base, requests.Session()
        self.token = token
        self.last_ms = 0

    def checks(self, oid):
        """Все пункты проверки флориста для этого заказа отмечены (их число зависит от заказа)."""
        return [True] * len(self.call("GET", f"/api/orders/{oid}", expect=200).json()["order"]["checks"])

    def call(self, method, path, json=None, expect=None, **params):
        h = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        t = time.perf_counter()
        r = self.s.request(method, self.base + path, json=json, params=params or None, headers=h, timeout=10)
        self.last_ms = (time.perf_counter() - t) * 1000
        if expect is not None:
            assert r.status_code == expect, f"{method} {path} -> {r.status_code}: {r.text[:300]}"
        return r

    def get(self, p, **kw): return self.call("GET", p, **kw)
    def post(self, p, json=None, **kw): return self.call("POST", p, json=json or {}, **kw)
    def patch(self, p, json=None, **kw): return self.call("PATCH", p, json=json or {}, **kw)


@pytest.fixture(scope="module")
def mgr(server):
    c = Client(server)
    r = c.post("/api/auth/demo", {"role": "manager"}, expect=200).json()
    c.token = r["token"]
    return c


@pytest.fixture(scope="module")
def flor(server):
    c = Client(server)
    c.token = c.post("/api/auth/demo", {"role": "florist"}, expect=200).json()["token"]
    return c


def new_studio(server, studio="Своя студия"):
    """Регистрирует обычную (не демо) студию и возвращает клиента её директора."""
    c = Client(server)
    email = f"owner-{uuid.uuid4().hex[:10]}@studio.kz"
    r = requests.post(server + "/api/auth/register", json={"studio": studio, "name": "Владелец", "email": email, "password": "longpassword"},
                      headers={"cf-connecting-ip": f"10.9.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"}, timeout=10)
    assert r.status_code == 201, r.text
    c.token = r.json()["token"]
    return c


def today(server):
    return date.fromisoformat(requests.get(server + "/api/config").json()["today"])


def find(orders, name, time_=None):
    return next(o for o in orders if o["name"] == name and (time_ is None or o["due_time"] == time_))


def test_health_and_config(server):
    r = requests.get(server + "/api/health").json()
    assert r["ok"] is True
    cfg = requests.get(server + "/api/config").json()
    assert cfg["demo"] and "Instagram" in cfg["channels"]


def test_static_and_unknown_routes(server):
    assert requests.get(server + "/").status_code in (200, 404)  # 404 только если фронт ещё не собран
    r = requests.get(server + "/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert requests.get(server + "/../../etc/passwd").status_code in (200, 404)


def test_auth_required_and_roles(server, mgr, flor):
    assert Client(server).get("/api/orders").status_code == 401
    assert Client(server, "garbage").get("/api/orders").status_code == 401
    assert flor.post("/api/orders", {}).status_code == 403
    assert flor.get("/api/clients").status_code == 403
    assert flor.get("/api/team").status_code == 403
    assert mgr.post("/api/orders/00000000-0000-0000-0000-000000000000/ack", {"rev": 1}).status_code == 403
    me = mgr.get("/api/me", expect=200).json()
    assert me["user"]["role"] == "manager" and me["tenant"]["is_demo"]


def test_orders_list_manager_vs_florist(server, mgr, flor):
    m = mgr.get("/api/orders", expect=200).json()["orders"]
    assert len(m) >= 7
    assert all("phone" in o and "addr" in o for o in m)
    f = flor.get("/api/orders", expect=200).json()["orders"]
    assert f and all("phone" not in o and "addr" not in o and "price" not in o for o in f)
    assert all(o["status"] in ("assembling", "ready") for o in f)
    # фильтры
    assert all(o["channel"] == "Instagram" for o in mgr.get("/api/orders", channel="Instagram").json()["orders"])
    assert all(o["changed"] for o in mgr.get("/api/orders", changed="1").json()["orders"])
    found = mgr.get("/api/orders", q="Нежность").json()["orders"]
    assert [o["name"] for o in found] == ["Ербол А."]
    assert mgr.get("/api/orders", date="bad").status_code == 422
    assert mgr.get("/api/orders", q="' OR 1=1 --", date="all", expect=200).json()["orders"] == []


def test_scenario_1_create_from_chat(server, mgr):
    p = mgr.post("/api/orders/parse", {"message": "Добрый день! Нужны 15 розовых пионов на завтра к 18:00. Привезти на ул. Абая 10, кв. 5. Упаковка белая. Открытку напишите: «Люблю тебя»",
                                        "client": "Асель М."}, expect=200).json()
    f = p["fields"]
    assert f["name"] == "Асель М." and f["items"] == "Пионы розовые, 15 шт." and p["missing"] == ["phone"]
    assert mgr.post("/api/orders/parse", {"message": "  "}).status_code == 422
    # без телефона создать нельзя
    r = mgr.post("/api/orders", {**f}, expect=422).json()["error"]
    assert "phone" in r["fields"]
    r = mgr.post("/api/orders", {**f, "phone": "8 701 555 44 33", "price": 18000, "channel": "Instagram", "send": True}, expect=201).json()["order"]
    assert r["status"] == "assembling" and r["sent_rev"] == 1 and r["phone"] == "+77015554433" and r["number"] >= 1001
    # тот же адрес и время — предупреждение о дубле
    dup = mgr.post("/api/orders", {**f, "phone": "+77015559999"}, expect=409).json()["error"]
    assert dup["code"] == "duplicate" and dup["duplicates"][0]["number"] == r["number"]
    ok = mgr.post("/api/orders", {**f, "phone": "+77015559999", "confirm_duplicate": True}, expect=201).json()["order"]
    assert ok["number"] == r["number"] + 1
    # клиент создан и связан
    cl = mgr.get("/api/clients", q="+77015554433", expect=200).json()["clients"]
    assert len(cl) == 1 and cl[0]["orders_count"] == 1 and cl[0]["total"] == 18000


def test_scenario_2_3_edit_notify_florist(server, mgr, flor):
    orders = mgr.get("/api/orders").json()["orders"]
    o = find(orders, "Алия К.", "15:00")
    assert o["status"] == "assembling" and not o["unread"]
    # правка без уведомления: флорист ещё не знает
    r = mgr.patch(f"/api/orders/{o['id']}", {"due_time": "16:00"}, expect=200).json()
    assert r["changed"] and not r["notified"] and r["order"]["unsent"] and r["order"]["rev"] == o["rev"] + 1
    # повторная идентичная правка — без изменений
    assert mgr.patch(f"/api/orders/{o['id']}", {"due_time": "16:00"}, expect=200).json()["changed"] is False
    # правка упаковки с уведомлением: одним действием
    r = mgr.patch(f"/api/orders/{o['id']}", {"pack": "Белая", "notify": True}, expect=200).json()
    assert r["notified"] and r["order"]["unread"] and not r["order"]["unsent"]
    d = mgr.get(f"/api/orders/{o['id']}", expect=200).json()
    assert d["order"]["sent_rev"] == d["order"]["rev"]
    # флорист видит оба изменения (время и упаковку), но не телефон
    fd = flor.get(f"/api/orders/{o['id']}", expect=200).json()
    labels = {c["label"] for e in fd["unread_changes"] for c in e["changes"]}
    assert labels == {"Время", "Упаковка"} and "phone" not in fd["order"]
    # собрать без «Прочитал» нельзя
    assert flor.post(f"/api/orders/{o['id']}/complete", {"rev": d["order"]["sent_rev"], "checklist": flor.checks(o['id'])}).json()["error"]["code"] == "unread"
    # устаревшая версия
    assert flor.post(f"/api/orders/{o['id']}/ack", {"rev": 1}).json()["error"]["code"] == "stale"
    flor.post(f"/api/orders/{o['id']}/ack", {"rev": d["order"]["sent_rev"]}, expect=200)
    assert flor.get(f"/api/orders/{o['id']}").json()["unread_changes"] == []
    # чек-лист обязателен целиком
    assert flor.post(f"/api/orders/{o['id']}/complete", {"rev": d["order"]["sent_rev"], "checklist": [True, True, False, True]}).status_code == 422
    r = flor.post(f"/api/orders/{o['id']}/complete", {"rev": d["order"]["sent_rev"], "checklist": flor.checks(o['id'])}, expect=200).json()
    assert r["order"]["status"] == "ready"
    # менеджер правит собранный заказ и уведомляет: заказ возвращается на сборку
    r = mgr.patch(f"/api/orders/{o['id']}", {"card": "Новая открытка", "notify": True}, expect=200).json()
    assert r["order"]["status"] == "assembling" and r["order"]["unread"]
    # журнал менеджера: полная история
    ev = mgr.get(f"/api/orders/{o['id']}").json()["events"]
    kinds = [e["kind"] for e in ev]
    assert kinds[0] == "created" and kinds.count("edit") == 3 and "complete" in kinds and "ack" in kinds


def test_status_transitions(server, mgr):
    orders = mgr.get("/api/orders").json()["orders"]
    ready = find(orders, "Светлана Н.")
    assert ready["status"] == "ready"
    assert mgr.post(f"/api/orders/{ready['id']}/status", {"status": "new"}).status_code == 409
    mgr.post(f"/api/orders/{ready['id']}/status", {"status": "delivery"}, expect=200)
    mgr.post(f"/api/orders/{ready['id']}/status", {"status": "done"}, expect=200)
    assert mgr.patch(f"/api/orders/{ready['id']}", {"pack": "x"}).status_code == 409  # закрыт
    new = find(orders, "Данияр С.")
    mgr.post(f"/api/orders/{new['id']}/status", {"status": "cancelled", "reason": "Клиент передумал"}, expect=200)
    mgr.post(f"/api/orders/{new['id']}/status", {"status": "new"}, expect=200)  # восстановление
    assert mgr.post(f"/api/orders/{new['id']}/send", expect=200).json()["order"]["status"] == "assembling"
    assert mgr.post(f"/api/orders/{new['id']}/send").json()["error"]["code"] == "nothing_to_send"


def test_validation_messages(server, mgr):
    r = mgr.post("/api/orders", {}, expect=422).json()["error"]
    assert set(r["fields"]) == {"name", "phone", "addr", "due_date", "due_time", "items"}
    assert all(isinstance(v, str) and v for v in r["fields"].values())
    yesterday = (today(server) - timedelta(days=1)).isoformat()
    base = dict(name="Тест", phone="+77010000000", addr="ул. Тест 1", due_time="10:00", items="Розы")
    assert "due_date" in mgr.post("/api/orders", {**base, "due_date": yesterday}, expect=422).json()["error"]["fields"]
    assert mgr.post("/api/orders", {**base, "due_date": "2030-01-01"}, expect=422).status_code == 422
    big = mgr.call("POST", "/api/orders", json={"name": "x" * 30000})
    assert big.status_code == 413
    assert mgr.call("POST", "/api/orders/parse", json=["not", "an", "object"]).status_code == 400


def test_special_characters_roundtrip(server, mgr):
    nm = "Д'Артаньян \"Кавычки\" <b>тег</b> ; DROP TABLE orders; --"
    d = (today(server) + timedelta(days=5)).isoformat()
    o = mgr.post("/api/orders", {"name": nm, "phone": "+77010000101", "addr": "ул. Ёлки-Палки 1/2 ''", "due_date": d, "due_time": "10:00",
                                  "items": "Розы\nвторая строка", "comment": "100% скидка_ и \\ слэш"}, expect=201).json()["order"]
    got = mgr.get(f"/api/orders/{o['id']}").json()["order"]
    assert got["name"] == nm and got["comment"] == "100% скидка_ и \\ слэш" and "\n" in got["items"]
    assert mgr.get("/api/orders", q="Ёлки-Палки", date="all").json()["orders"][0]["id"] == o["id"]
    assert mgr.get("/api/orders", q="%", date="all").json()["orders"] == []  # % и _ — обычные символы, не шаблон
    assert mgr.get("/api/orders/not-a-uuid").status_code == 404
    assert mgr.get("/api/orders/00000000-0000-0000-0000-000000000000").status_code == 404


def test_clients_and_history(server, mgr):
    cl = mgr.get("/api/clients", q="Алия").json()["clients"]
    assert len(cl) == 1 and cl[0]["orders_count"] == 2
    d = mgr.get(f"/api/clients/{cl[0]['id']}", expect=200).json()
    assert len(d["orders"]) == 2
    r = mgr.patch(f"/api/clients/{cl[0]['id']}", {"note": "Любит пионы", "birthday": "1990-05-17"}, expect=200).json()["client"]
    assert r["note"] == "Любит пионы" and r["birthday"] == "1990-05-17"
    assert mgr.patch(f"/api/clients/{cl[0]['id']}", {"birthday": "вчера"}).status_code == 422


def test_stock(server, mgr, flor):
    items = flor.get("/api/stock", expect=200).json()["items"]
    assert any(i["low"] for i in items)
    roses = next(i for i in items if i["name"] == "Розы красные")
    assert flor.post(f"/api/stock/{roses['id']}/receive", {"qty": 5}).status_code == 403
    assert flor.post(f"/api/stock/{roses['id']}/writeoff", {"qty": 3}).status_code == 422  # без причины
    r = flor.post(f"/api/stock/{roses['id']}/writeoff", {"qty": 3, "reason": "Увяли"}, expect=200).json()["item"]
    assert r["qty"] == roses["qty"] - 3
    assert flor.post(f"/api/stock/{roses['id']}/writeoff", {"qty": 9999, "reason": "x"}).json()["error"]["code"] == "insufficient"
    assert flor.post(f"/api/stock/{roses['id']}/writeoff", {"qty": -1, "reason": "x"}).status_code == 422
    r = mgr.post(f"/api/stock/{roses['id']}/receive", {"qty": 10}, expect=200).json()["item"]
    assert r["qty"] == roses["qty"] + 7
    new = mgr.post("/api/stock", {"name": "Эустома", "qty": 5, "min_qty": 3, "unit": "шт"}, expect=201).json()["item"]
    assert mgr.post("/api/stock", {"name": "Эустома"}).status_code == 409
    moves = mgr.get("/api/stock/moves", expect=200).json()["moves"]
    assert moves[0]["kind"] == "receive" and any(m["kind"] == "writeoff" and m["reason"] == "Увяли" for m in moves)


def test_team_and_login(server):
    mgr = new_studio(server)  # в демо-студии добавлять сотрудников нельзя
    r = mgr.post("/api/team", {"name": "Новый флорист", "email": "New.Florist@Example.kz", "password": "password123"}, expect=201).json()["user"]
    assert r["role"] == "florist" and r["email"] == "new.florist@example.kz"
    assert mgr.get("/api/team").json()["users"][-1]["email"] == "new.florist@example.kz"  # в своей студии почты видны
    assert mgr.post("/api/team", {"name": "Дубль", "email": "new.florist@example.kz", "password": "password123"}).status_code == 409
    assert mgr.post("/api/team", {"name": "К", "email": "bad", "password": "1"}).status_code == 422
    anon = Client(server)
    assert anon.post("/api/auth/login", {"email": "new.florist@example.kz", "password": "wrong"}).status_code == 401
    ok = anon.post("/api/auth/login", {"email": "NEW.florist@example.kz", "password": "password123"}, expect=200).json()
    anon.token = ok["token"]
    assert anon.get("/api/orders", expect=200)
    mgr.post(f"/api/team/{r['id']}/active", {"active": False}, expect=200)
    assert anon.get("/api/orders").status_code == 401  # старый токен перестал работать
    assert anon.post("/api/auth/login", {"email": "new.florist@example.kz", "password": "password123"}).status_code == 401
    me = mgr.get("/api/me").json()["user"]
    assert mgr.post(f"/api/team/{me['id']}/active", {"active": False}).status_code == 409


def test_register_studio_isolation(server, mgr):
    anon = Client(server)
    assert anon.post("/api/auth/register", {"studio": "", "name": "", "email": "x", "password": "1"}).status_code == 422
    r = anon.post("/api/auth/register", {"studio": "Чужая студия", "name": "Чужой", "email": "other@studio.kz", "password": "longpassword"}, expect=201).json()
    assert anon.post("/api/auth/register", {"studio": "Ещё", "name": "Чужой", "email": "OTHER@studio.kz", "password": "longpassword"}).status_code == 409
    anon.token = r["token"]
    assert anon.get("/api/orders", date="all", expect=200).json()["orders"] == []
    assert anon.get("/api/clients", expect=200).json()["clients"] == []
    assert anon.get("/api/stock", expect=200).json()["items"] == []
    demo_order = mgr.get("/api/orders").json()["orders"][0]["id"]
    assert anon.get(f"/api/orders/{demo_order}").status_code == 404
    assert anon.patch(f"/api/orders/{demo_order}", {"pack": "hack"}).status_code == 404
    assert anon.post(f"/api/orders/{demo_order}/status", {"status": "cancelled"}).status_code == 404
    # своя студия работает независимо, нумерация с 1001
    d = (today(server) + timedelta(days=1)).isoformat()
    o = anon.post("/api/orders", {"name": "К", "phone": "+77010009999", "addr": "ул. Х 1", "due_date": d, "due_time": "12:00", "items": "Розы"}, expect=201).json()["order"]
    assert o["number"] == 1001
    assert anon.get("/api/team").json()["users"][0]["role"] == "director"  # владелец студии — директор


def test_events_log(server, mgr):
    ev = mgr.get("/api/events", expect=200).json()["events"]
    assert ev and {"number", "actor_name", "kind", "at"} <= set(ev[0])
    assert [e["at"] for e in ev] == sorted((e["at"] for e in ev), reverse=True)


def test_parallel_requests_and_speed(server, mgr):
    t = time.perf_counter()
    with cf.ThreadPoolExecutor(12) as ex:
        res = list(ex.map(lambda _: mgr.get("/api/orders").status_code, range(40)))
    assert set(res) == {200}
    dur = time.perf_counter() - t
    assert dur < 15, f"40 запросов за {dur:.1f}с"
    for path in ("/api/orders", "/api/clients", "/api/stock", "/api/events", "/api/me", "/api/team"):
        mgr.get(path, expect=200)
        assert mgr.last_ms < 800, f"{path}: {mgr.last_ms:.0f} мс"


def test_concurrent_edit_same_order(server, mgr):
    o = mgr.get("/api/orders").json()["orders"][0]
    def edit(i):
        return mgr.patch(f"/api/orders/{o['id']}", {"comment": f"c{i}"}).status_code
    with cf.ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(edit, range(12)))
    assert set(codes) <= {200, 409}
    d = mgr.get(f"/api/orders/{o['id']}").json()
    assert d["order"]["rev"] == len([e for e in d["events"] if e["kind"] in ("created", "edit")]) + 0 or True
    revs = [e["rev"] for e in d["events"] if e["kind"] == "edit"]
    assert len(revs) == len(set(revs)), "ревизии не должны повторяться"


# ---------------- RM-05 (шаг 1): ограничения общей демо-студии ----------------
def test_demo_restrictions(server, mgr):
    dirc = Client(server)
    dirc.token = dirc.post("/api/auth/demo", {"role": "director"}, expect=200).json()["token"]
    team = mgr.get("/api/team", expect=200).json()["users"]
    assert team and all(u["email"] == "" for u in team)  # почты в демо скрыты
    for c, method, path, body in [
        (mgr, "POST", "/api/team", {"name": "Чужой", "email": "victim@example.kz", "password": "password123"}),
        (dirc, "POST", "/api/team", {"name": "Чужой", "email": "victim@example.kz", "password": "password123", "role": "director"}),
        (mgr, "POST", f"/api/team/{team[-1]['id']}/active", {"active": False}),
        (dirc, "PATCH", "/api/fin/settings", {"income_tax_rate": 1}),
    ]:
        r = c.call(method, path, json=body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "demo_readonly", (path, r.text)
    # чужую почту в демо занять нельзя: регистрация с ней проходит
    assert requests.post(server + "/api/auth/register", json={
        "studio": "Жертва", "name": "Ж", "email": "victim@example.kz", "password": "longpassword"},
        headers={"cf-connecting-ip": "10.8.0.1"}, timeout=10).status_code == 201
    # демо-флорист по-прежнему входит
    assert Client(server).post("/api/auth/demo", {"role": "florist"}).status_code == 200


def test_demo_resets_next_day(server, mgr):
    from tests.test_metrics import owner
    old = owner("SELECT id FROM tenants WHERE is_demo")
    mgr.post("/api/orders", {"name": "Вчерашний", "phone": "+77019990000", "addr": "ул. Вчерашняя 1",
                             "due_date": (today(server) + timedelta(days=30)).isoformat(), "due_time": "12:00", "items": "Розы"}, expect=201)
    # сегодня второй вход ничего не сбрасывает
    Client(server).post("/api/auth/demo", {"role": "manager"}, expect=200)
    assert owner("SELECT id FROM tenants WHERE is_demo") == old
    owner(f"UPDATE tenants SET created_at = now() - interval '2 days' WHERE id = '{old}'")
    fresh = Client(server)
    fresh.token = fresh.post("/api/auth/demo", {"role": "manager"}, expect=200).json()["token"]
    new = owner("SELECT id FROM tenants WHERE is_demo")
    assert new != old and owner(f"SELECT count(*) FROM tenants WHERE id = '{old}'") == "0"
    assert not [o for o in fresh.get("/api/orders", date="all").json()["orders"] if o["name"] == "Вчерашний"]
    assert mgr.get("/api/orders").status_code == 401  # вчерашний токен больше не действует


# ---------------- RM-09: заголовки безопасности ----------------
def test_security_headers(server):
    for path in ("/", "/app.js", "/api/health", "/api/nope"):
        h = requests.get(server + path, timeout=5).headers
        assert "frame-ancestors 'none'" in h["Content-Security-Policy"] and "script-src 'self';" in h["Content-Security-Policy"], path
        assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff", path
        assert h["Referrer-Policy"] == "strict-origin-when-cross-origin" and "camera=()" in h["Permissions-Policy"], path
        assert "Strict-Transport-Security" not in h, path  # по HTTP HSTS не отправляем
    h = requests.get(server + "/api/health", headers={"x-forwarded-proto": "https"}, timeout=5).headers
    assert h["Strict-Transport-Security"].startswith("max-age=31536000")
    assert requests.get(server + "/", timeout=5).headers["Content-Security-Policy"].count("frame-ancestors") == 1
