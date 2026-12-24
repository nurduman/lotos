"""Касса: поступления пишутся при любом изменении «Внесено», отметка чека, сверка с отчётом кассы, изоляция и роли."""
from tests.test_api import Client, new_studio
from tests.test_bulk_kind import _item, _order
from tests.test_order_stock_roles import _staff


def _pay(c, o, amount, method):
    r = c.patch(f"/api/orders/{o['id']}", {"paid": amount, "pay_method": method, "base_rev": o["rev"]}, expect=200)
    return r.json()["order"]


def test_payments_logged_and_reconciled(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    rose = _item(boss, "Розы кассы", 50, 900)
    o = _order(server, mg, [{"item_id": rose, "qty": 5}], price=10000, paid=3000, pay_method="Kaspi")
    o = _pay(mg, o, 10000, "Наличные")          # доплата 7000 наличными
    o2 = _order(server, mg, [{"item_id": rose, "qty": 2}], price=5000)
    o2 = _pay(mg, o2, 5000, "Карта")
    o2 = _pay(mg, o2, 4000, "Карта")           # исправили: внесли меньше — строка с минусом

    r = mg.get("/api/cash", expect=200).json()
    assert [(p["amount"], p["method"]) for p in r["items"]] == [(3000, "Kaspi"), (7000, "Наличные"), (5000, "Карта"), (-1000, "Карта")]
    assert r["totals"] == {"Kaspi": 3000, "Наличные": 7000, "Карта": 4000} and r["total"] == 14000
    assert all(p["actor_name"] == "Сотрудник manager" for p in r["items"])
    assert r["no_receipt"] == 3 and r["no_receipt_sum"] == 15000 and r["closing"] is None

    # чек: номер или «выбит»; строку-исправление отметить нельзя
    cash = next(p for p in r["items"] if p["method"] == "Наличные")
    assert mg.patch(f"/api/payments/{cash['id']}", {"receipt": "Чек 000123"}, expect=200).json()["receipt"] == "Чек 000123"
    minus = next(p for p in r["items"] if p["amount"] < 0)
    assert mg.patch(f"/api/payments/{minus['id']}", {"receipt": "выбит"}).status_code == 404
    assert mg.patch(f"/api/payments/{cash['id']}", {"receipt": "x" * 41}).status_code == 422
    assert mg.get("/api/cash").json()["no_receipt"] == 2

    # сверка: в кассе наличных на 500 меньше
    day = r["day"]
    rr = mg.call("PUT", "/api/cash/closing", json={"day": day, "sums": {"Наличные": 6500, "Карта": 4000, "Kaspi": 3000}, "note": "Z-отчёт №12"}, expect=200).json()
    assert rr["diff"] == {"Kaspi": 0, "Карта": 0, "Наличные": -500} and rr["closing"]["note"] == "Z-отчёт №12"
    # повторное сохранение — перезапись, не дубль
    rr = mg.call("PUT", "/api/cash/closing", json={"day": day, "sums": {"Наличные": 7000, "Карта": 4000, "Kaspi": 3000}}, expect=200).json()
    assert set(rr["diff"].values()) == {0}
    bad = mg.call("PUT", "/api/cash/closing", json={"day": day, "sums": {"Наличные": -1, "Биткоин": 5}})
    assert bad.status_code == 422 and set(bad.json()["error"]["fields"]) == {"Наличные", "Биткоин"}
    assert mg.call("PUT", "/api/cash/closing", json={"day": "2099-01-01", "sums": {}}).status_code == 422
    assert mg.get("/api/cash", day="вчера").status_code == 422
    assert mg.get("/api/cash", day="2020-06-01").json()["items"] == []


def test_cash_isolation_and_roles(server):
    a = new_studio(server)
    rose = _item(a, "Розы А", 10, 900)
    o = _order(server, a, [{"item_id": rose, "qty": 1}], price=900, paid=900, pay_method="Kaspi")
    pid = a.get("/api/cash").json()["items"][0]["id"]
    b = new_studio(server)
    assert b.get("/api/cash").json()["items"] == []
    assert b.patch(f"/api/payments/{pid}", {"receipt": "выбит"}).status_code == 404
    _, fl = _staff(server, a, "florist")
    assert fl.get("/api/cash").status_code == 403
    assert fl.patch(f"/api/payments/{pid}", {"receipt": "выбит"}).status_code == 403
    assert Client(server).get("/api/cash").status_code == 401
    assert o["paid"] == 900
