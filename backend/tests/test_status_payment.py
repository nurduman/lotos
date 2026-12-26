"""Статусы и оплата (отзыв 26.12): менеджер или директор сам отмечает «Собран» со списанием со склада;
недоплаченный заказ закрывается только с принятой доплатой или явно «с долгом» и причиной."""
from tests.test_api import new_studio
from tests.test_bulk_kind import _order
from tests.test_order_stock_roles import _item, _staff


def _events(c, oid):
    return [e["text"] for e in c.get(f"/api/orders/{oid}").json()["events"]]


def test_manager_marks_ready_and_stock_written_off(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    rose = _item(boss, "Розы статус", 20, 900)["id"]
    o = _order(server, mg, [{"item_id": rose, "qty": 5}], price=4500)

    # без передачи флористу: директор собрал сам
    r = boss.post(f"/api/orders/{o['id']}/status", {"status": "ready"}, expect=200).json()["order"]
    assert r["status"] == "ready" and r["stock_done"]
    assert next(i for i in boss.get("/api/stock").json()["items"] if i["id"] == rose)["qty"] == 15
    assert any("Собран без передачи флористу" in t for t in _events(boss, o["id"]))
    # повторно не списывает
    boss.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    assert next(i for i in boss.get("/api/stock").json()["items"] if i["id"] == rose)["qty"] == 15

    # на сборке у флориста: менеджер отмечает вместо него
    o2 = _order(server, mg, [{"item_id": rose, "qty": 2}], price=1800)
    mg.post(f"/api/orders/{o2['id']}/send", {}, expect=200)
    mg.post(f"/api/orders/{o2['id']}/status", {"status": "ready"}, expect=200)
    assert any("вместо флориста" in t for t in _events(mg, o2["id"]))
    assert next(i for i in mg.get("/api/stock").json()["items"] if i["id"] == rose)["qty"] == 13

    # флорист статус не меняет
    _, fl = _staff(server, boss, "florist")
    assert fl.post(f"/api/orders/{o2['id']}/status", {"status": "done"}).status_code == 403


def test_done_requires_payment_or_explicit_debt(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    rose = _item(boss, "Розы оплата", 20, 1000)["id"]
    o = _order(server, mg, [{"item_id": rose, "qty": 10}], price=10000, paid=3000, pay_method="Kaspi")
    mg.post(f"/api/orders/{o['id']}/status", {"status": "ready"}, expect=200)

    r = mg.post(f"/api/orders/{o['id']}/status", {"status": "done"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "unpaid" and r.json()["error"]["left"] == 7000
    # в доставку — можно, деньги ещё не все
    mg.post(f"/api/orders/{o['id']}/status", {"status": "delivery"}, expect=200)
    assert mg.post(f"/api/orders/{o['id']}/status", {"status": "done"}).status_code == 409

    # неверная доплата
    for bad in ({"amount": 0, "method": "Kaspi"}, {"amount": 8000, "method": "Kaspi"}, {"amount": 500, "method": "Бартер"}, {"amount": "500", "method": "Kaspi"}):
        assert mg.post(f"/api/orders/{o['id']}/status", {"status": "done", "pay": bad}).status_code == 422
    # частичная доплата без «с долгом» — не закрывает и ничего не записывает
    assert mg.post(f"/api/orders/{o['id']}/status", {"status": "done", "pay": {"amount": 2000, "method": "Наличные"}}).status_code == 409
    assert mg.get(f"/api/orders/{o['id']}").json()["order"]["paid"] == 3000

    # с долгом — только с причиной
    assert mg.post(f"/api/orders/{o['id']}/status", {"status": "done", "debt_ok": True}).status_code == 422

    # доплата всей суммы закрывает заказ и попадает в кассу
    r = mg.post(f"/api/orders/{o['id']}/status", {"status": "done", "pay": {"amount": 7000, "method": "Наличные"}}, expect=200).json()["order"]
    assert r["status"] == "done" and r["paid"] == 10000 and r["pay"] == "Оплачено"
    day = mg.get("/api/config").json()["today"]
    cash = mg.get(f"/api/cash?day={day}").json()
    assert cash["totals"].get("Наличные") == 7000
    assert any("Принята доплата 7" in t for t in _events(mg, o["id"]))

    # закрыть с долгом: остаток виден в истории
    o2 = _order(server, mg, [{"item_id": rose, "qty": 1}], price=1000)
    mg.post(f"/api/orders/{o2['id']}/status", {"status": "ready"}, expect=200)
    r = mg.post(f"/api/orders/{o2['id']}/status", {"status": "done", "debt_ok": True, "reason": "доплатит в пятницу",
                                                   "pay": {"amount": 400, "method": "Kaspi"}}, expect=200).json()["order"]
    assert r["status"] == "done" and r["paid"] == 400 and r["pay"] == "Предоплата"
    assert any("Закрыт с долгом 600" in t and "доплатит в пятницу" in t for t in _events(mg, o2["id"]))

    # полностью оплаченный закрывается как раньше
    o3 = _order(server, mg, [{"item_id": rose, "qty": 1}], price=1000, paid=1000, pay_method="Карта")
    mg.post(f"/api/orders/{o3['id']}/status", {"status": "ready"}, expect=200)
    mg.post(f"/api/orders/{o3['id']}/status", {"status": "done"}, expect=200)
