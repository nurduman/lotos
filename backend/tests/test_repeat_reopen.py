"""Этап 5: возврат заказа из «Выполнен» (PRD-5) и повторные продажи — фильтр клиентов и «год назад заказывал(а)» (PRD-4)."""
from datetime import timedelta

from tests.test_api import new_studio, today
from tests.test_loyalty import _bal, _done
from tests.test_metrics import owner
from tests.test_order_stock_roles import _item, _order, _staff


def _loyal(d, pct, mx):
    d.call("PUT", "/api/settings/loyalty", json={"cashback_pct": pct, "bonus_max_pct": mx}, expect=200)


def _events(d, oid):
    return d.get(f"/api/orders/{oid}", expect=200).json()["events"]


def test_reopen_roles_bonuses_and_redone_once(server):
    d = new_studio(server)
    _loyal(d, 5, 30)
    phone = "+77017770011"
    o = _done(server, d, _order(server, d, items="Розы", price=10000, paid=10000, phone=phone, name="Асель").json()["order"])
    assert o["bonus_accrued"] == 500 and _bal(d, o) == 500
    _, mg = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    assert mg.post(f"/api/orders/{o['id']}/reopen", {"status": "delivery", "reason": "ошибка"}).status_code == 403
    assert fl.post(f"/api/orders/{o['id']}/reopen", {"status": "delivery", "reason": "ошибка"}).status_code == 403
    # валидация: статус и причина
    e = d.post(f"/api/orders/{o['id']}/reopen", {"status": "new", "reason": ""}, expect=422).json()["error"]["fields"]
    assert set(e) == {"status", "reason"}
    assert d.post(f"/api/orders/{o['id']}/reopen", {"status": "ready", "reason": "x" * 301}).status_code == 422
    # чужая студия не видит заказ
    assert new_studio(server).post(f"/api/orders/{o['id']}/reopen", {"status": "ready", "reason": "x"}).status_code == 404
    r = d.post(f"/api/orders/{o['id']}/reopen", {"status": "delivery", "reason": "  Менеджер нажал   не тот заказ "}, expect=200).json()["order"]
    assert (r["status"], r["reopened"], r["bonus_accrued"], r["paid"]) == ("delivery", 1, 0, 10000)
    assert _bal(d, o) == 0
    ev = _events(d, o["id"])[-1]
    assert ev["kind"] == "reopen" and "Причина: Менеджер нажал не тот заказ" in ev["text"] and "−500" in ev["text"]
    # второй раз подряд — уже не «Выполнен»
    assert d.post(f"/api/orders/{o['id']}/reopen", {"status": "ready", "reason": "ещё"}).status_code == 409
    # повторное «Выполнен» — бонусы снова начислены, итого ровно один раз
    d.post(f"/api/orders/{o['id']}/status", {"status": "done"}, expect=200)
    assert _bal(d, o) == 500
    assert owner(f"SELECT sum(delta) FROM bonus_moves WHERE order_id = '{o['id']}'") == "500"
    # журнал «Возвраты» и метка видна менеджеру; уведомление менеджеру — событие от директора
    j = mg.get("/api/events?kind=reopen", expect=200).json()["events"]
    assert [x["order_id"] for x in j] == [o["id"]]
    assert mg.get("/api/events?kind=drop").status_code == 422
    assert any(n.get("kind") == "reopen" for n in mg.get("/api/notifications", expect=200).json()["items"])
    assert mg.get(f"/api/orders/{o['id']}").json()["order"]["reopened"] == 1


def test_reopen_when_bonuses_already_spent(server):
    d = new_studio(server)
    _loyal(d, 10, 50)
    phone = "+77017770022"
    a = _done(server, d, _order(server, d, items="Розы", price=10000, paid=10000, phone=phone, name="Ерлан").json()["order"])
    assert _bal(d, a) == 1000
    # потратил 600 бонусов на следующий заказ
    b = _order(server, d, items="Тюльпаны", price=5000, bonus_used=600, phone=phone, name="Ерлан", confirm_duplicate=True)
    assert b.status_code == 201, b.text
    assert _bal(d, a) == 400
    r = d.post(f"/api/orders/{a['id']}/reopen", {"status": "ready", "reason": "ошибка"}, expect=200).json()["order"]
    assert _bal(d, a) == 0 and r["bonus_accrued"] == 600  # списали только остаток, баланс не в минусе
    assert "уже потратил 600" in _events(d, a["id"])[-1]["text"]
    d.post(f"/api/orders/{a['id']}/status", {"status": "done", "debt_ok": True}, expect=200)
    assert _bal(d, a) == 400  # доначислили 400 — всего за заказ 1000, как и было


def test_client_filter_and_isolation(server):
    d = new_studio(server)
    t = today(server)
    rose = _item(d, "Пионы", 100, 2500)
    big = _done(server, d, _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 50}], price=125000, paid=125000,
                                  phone="+77017770101", name="Крупный").json()["order"])
    small = _done(server, d, _order(server, d, items="Розы", price=8000, paid=8000, phone="+77017770102", name="Малый").json()["order"])
    _order(server, d, items="Розы", price=200000, phone="+77017770103", name="Не выполнен")  # не выполнен — не считается
    y0 = f"{t.year}-01-01"
    to = (t + timedelta(days=1)).isoformat()
    rows = d.get(f"/api/clients?sum_min=100000&from={y0}&to={to}", expect=200).json()["clients"]
    assert [(x["name"], x["total"], x["orders_count"]) for x in rows] == [("Крупный", 125000, 1)]
    assert [x["name"] for x in d.get(f"/api/clients?sum_min=1&sum_max=10000&from={y0}&to={to}").json()["clients"]] == ["Малый"]
    assert [x["name"] for x in d.get(f"/api/clients?flower=пион&from={y0}&to={to}").json()["clients"]] == ["Крупный"]
    # сортировка по сумме
    assert [x["name"] for x in d.get(f"/api/clients?orders_min=1&from={y0}&to={to}").json()["clients"]] == ["Крупный", "Малый"]
    # «не заказывал N дней»: заказы на завтра — все «свежие»
    assert d.get("/api/clients?idle_days=30").json()["clients"] == []
    # ошибки фильтра — по полям
    e = d.get("/api/clients?sum_min=abc&from=2026-13-01").json()["error"]["fields"]
    assert set(e) == {"sum_min", "from"}
    assert "sum_max" in d.get("/api/clients?sum_min=500&sum_max=100").json()["error"]["fields"]
    # роли и изоляция
    _, fl = _staff(server, d, "florist")
    assert fl.get("/api/clients?sum_min=1").status_code == 403
    assert new_studio(server).get(f"/api/clients?sum_min=1&from={y0}&to={to}").json()["clients"] == []
    assert big["client_id"] != small["client_id"]


def test_anniversary_reminders(server):
    d = new_studio(server)
    t = today(server)
    a = _done(server, d, _order(server, d, items="Розы для мамы", price=10000, paid=10000, phone="+77017770201", name="Асель",
                                recipient_name="Мама", recipient_phone="+77017770202").json()["order"])
    b = _done(server, d, _order(server, d, items="Тюльпаны", price=9000, paid=9000, phone="+77017770203", name="Дана").json()["order"])
    c = _done(server, d, _order(server, d, items="Лилии", price=9000, paid=9000, phone="+77017770204", name="Гульнар").json()["order"])
    year_ago = lambda n: (t.replace(year=t.year - 1) + timedelta(days=n)).isoformat()  # noqa: E731
    owner(f"UPDATE orders SET due_date = '{year_ago(2)}' WHERE id = '{a['id']}'")
    owner(f"UPDATE orders SET due_date = '{year_ago(1)}' WHERE id = '{b['id']}'")
    owner(f"UPDATE orders SET due_date = '{year_ago(5)}' WHERE id = '{c['id']}'")  # годовщина через 5 дней — рано
    r = d.get("/api/reminders", expect=200).json()
    got = {x["client_name"]: x for x in r["anniv"]}
    assert set(got) == {"Асель", "Дана"} and r["anniv_days"] == 2
    assert got["Асель"]["recipient_name"] == "Мама" and got["Асель"]["days_left"] == 2 and got["Асель"]["id"] == a["id"]
    # у Даны уже есть заказ рядом с годовщиной — напоминания нет
    _order(server, d, items="Розы", price=5000, phone="+77017770203", name="Дана", confirm_duplicate=True)
    assert {x["client_name"] for x in d.get("/api/reminders").json()["anniv"]} == {"Асель"}
    # «Скрыть»
    _, mg = _staff(server, d, "manager")
    mg.post(f"/api/reminders/anniv/{a['id']}/hide", {}, expect=200)
    assert d.get("/api/reminders").json()["anniv"] == []
    # роли и чужая студия
    _, fl = _staff(server, d, "florist")
    assert fl.get("/api/reminders").status_code == 403
    assert new_studio(server).post(f"/api/reminders/anniv/{c['id']}/hide", {}).status_code == 404
