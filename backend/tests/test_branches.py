"""Несколько точек: прежние данные уходят в основную точку, заказы и склад по точкам, привязка сотрудника ограничивает
его на сервере, касса и сводка директора по точкам, чужая студия точек не видит."""
import requests

from tests.test_api import Client, new_studio
from tests.test_bulk_kind import _order
from tests.test_order_stock_roles import _item, _staff


def test_branches_flow(server):
    boss = new_studio(server)
    mg_u, mg = _staff(server, boss, "manager")
    fl_u, fl = _staff(server, boss, "florist")
    boss_id = next(u["id"] for u in boss.get("/api/team").json()["users"] if u["role"] == "director")
    rose = _item(boss, "Розы точки", 50, 900)["id"]
    old = _order(server, mg, [{"item_id": rose, "qty": 2}], price=1800)

    # пока точек нет — всё как раньше
    assert boss.get("/api/branches").json()["branches"] == []
    assert mg.post("/api/team/x/branch", {}).status_code == 403  # только директор

    r = boss.post("/api/branches", {"name": "ТРЦ Mega", "addr": "Розыбакиева, 247", "main_name": "Абая, 10"}, expect=201).json()
    main, mega = [b["id"] for b in r["branches"]]
    assert [b["name"] for b in r["branches"]] == ["Абая, 10", "ТРЦ Mega"]
    assert boss.post("/api/branches", {"name": "трц mega"}).status_code == 409
    assert boss.post("/api/branches", {"name": "ТРЦ Mega"}).status_code == 409
    assert boss.post("/api/branches", {"name": " "}).status_code == 422

    # прежние заказ и склад — в основной точке; новый заказ без точки — тоже
    assert mg.get(f"/api/orders/{old['id']}").json()["order"]["branch_id"] == main
    stock = {i["id"]: i for i in mg.get("/api/stock").json()["items"]}
    assert stock[rose]["branch_id"] == main
    o2 = _order(server, mg, [{"item_id": rose, "qty": 1}], price=900)
    assert mg.get(f"/api/orders/{o2['id']}").json()["order"]["branch_id"] == main

    # склад второй точки: та же позиция под тем же названием
    tulip = mg.post("/api/stock", {"name": "Розы точки", "qty": 30, "price": 800, "branch_id": mega}, expect=201).json()["item"]
    assert tulip["branch_id"] == mega
    assert mg.post("/api/stock", {"name": "Розы точки", "qty": 1, "branch_id": mega}).status_code == 409
    assert {i["id"] for i in mg.get(f"/api/stock?branch={mega}").json()["items"]} == {tulip["id"]}

    # заказ в точку Mega: цветы только со склада Mega
    day = mg.get("/api/config").json()["today"]
    body = {"confirm_duplicate": True, "name": "Айгерим", "phone": "+77011112233", "addr": "Абая 1", "due_date": day, "due_time": "12:00", "items": "",
            "lines": [{"item_id": rose, "qty": 1}], "price": 900, "branch_id": mega}
    r = mg.post("/api/orders", body)
    assert r.status_code == 422 and "другой точки" in r.json()["error"]["fields"]["lines"]
    body["lines"] = [{"item_id": tulip["id"], "qty": 2}]
    om = mg.post("/api/orders", body, expect=201).json()["order"]
    assert om["branch_id"] == mega
    assert mg.post("/api/orders", {**body, "branch_id": "00000000-0000-0000-0000-000000000000"}).status_code == 422
    ids = {o["id"] for o in mg.get(f"/api/orders?date=all&branch={mega}").json()["orders"]}
    assert ids == {om["id"]}
    assert len(mg.get("/api/orders?date=all").json()["orders"]) == 3

    # перенос заказа: нельзя, если состав с другого склада; можно без состава со склада
    assert mg.post(f"/api/orders/{om['id']}/branch", {"branch_id": main}).status_code == 409
    o3 = mg.post("/api/orders", {**body, "lines": [], "items": "Букет на выбор флориста", "branch_id": main}, expect=201).json()["order"]
    assert mg.post(f"/api/orders/{o3['id']}/branch", {"branch_id": mega}, expect=200).json()["branch_id"] == mega

    # флорист привязан к Mega: видит только её заказы и склад, что бы ни прислал интерфейс
    boss.post(f"/api/team/{fl_u['id']}/branch", {"branch_id": mega}, expect=200)
    mg.post(f"/api/orders/{om['id']}/send", {}, expect=200)
    mg.post(f"/api/orders/{old['id']}/send", {}, expect=200)
    q = {o["id"] for o in fl.get(f"/api/orders?date=all&branch={main}").json()["orders"]}
    assert q == {om["id"]}
    assert fl.get(f"/api/orders/{old['id']}").status_code == 404
    assert {i["id"] for i in fl.get("/api/stock").json()["items"]} == {tulip["id"]}
    assert fl.post(f"/api/stock/{rose}/writeoff", {"qty": 1, "reason": "сломалась"}).status_code == 404
    assert fl.post(f"/api/stock/{tulip['id']}/writeoff", {"qty": 1, "reason": "сломалась"}).status_code == 200
    assert boss.post(f"/api/team/{boss_id}/branch", {"branch_id": mega}).status_code == 422  # директора не привязываем

    # менеджер, привязанный к основной точке, не трогает заказы Mega
    boss.post(f"/api/team/{mg_u['id']}/branch", {"branch_id": main}, expect=200)
    assert mg.get(f"/api/orders/{om['id']}").status_code == 404
    assert mg.post("/api/orders", {**body, "branch_id": mega}).status_code == 422
    assert mg.patch(f"/api/stock/{tulip['id']}", {"price": 1}).status_code == 404
    boss.post(f"/api/team/{mg_u['id']}/branch", {"branch_id": None}, expect=200)

    # касса: у каждой точки своя сверка; без точки при нескольких точках — нельзя
    mg.patch(f"/api/orders/{om['id']}", {"paid": om["price"], "pay_method": "Kaspi"}, expect=200)
    cm = mg.get(f"/api/cash?day={day}&branch={mega}").json()
    assert cm["total"] == om["price"] and all(p["number"] == om["number"] for p in cm["items"])
    assert mg.call("PUT", "/api/cash/closing", {"day": day, "sums": {"Kaspi": 1}}).status_code == 422
    r = mg.call("PUT", "/api/cash/closing", {"day": day, "sums": {"Kaspi": om["price"] - 500}, "branch_id": mega}, expect=200).json()
    assert r["diff"] == {"Kaspi": -500}
    assert mg.get(f"/api/cash?day={day}&branch={main}").json()["closing"] is None

    # сводка директора
    assert mg.get("/api/branches/summary").status_code == 403
    month = day[:7]
    s = boss.get(f"/api/branches/summary?month={month}").json()
    by = {b["id"]: b for b in s["branches"]}
    assert by[mega]["orders"] == 2 and by[mega]["amount"] == om["price"] * 2
    assert s["total"]["orders"] == sum(b["orders"] for b in s["branches"])
    assert by[mega]["staff"] == 1
    assert by[mega]["received"] == om["price"]
    assert boss.get("/api/branches/summary?month=2030-13").status_code == 422

    # переименование и чужая студия
    assert len(boss.call("PATCH", f"/api/branches/{mega}", {"name": "Mega Alma-Ata", "addr": ""}, expect=200).json()["branches"]) == 2
    other = new_studio(server)
    assert other.get("/api/branches").json()["branches"] == []
    assert other.call("PATCH", f"/api/branches/{mega}", {"name": "взлом"}).status_code == 404
    assert other.post("/api/orders", {**body, "lines": [], "items": "x", "branch_id": mega}).status_code == 422
    assert requests.get(f"{server}/api/branches", timeout=5).status_code == 401
