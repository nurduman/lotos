"""Склад: цветы и материалы, приход по накладной; цена букета только по цветам; проверка флориста по заказу;
открытка подтверждается менеджером при передаче; «послезавтра» на доске; услуги в заказе."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from app.domain import rules
from tests.test_api import Client, new_studio
from tests.test_critical import _qty
from tests.test_order_stock_roles import _order as _post_order, _staff


def _item(c, name, qty, price, unit="шт"):
    return c.post("/api/stock", {"name": name, "unit": unit, "qty": qty, "min_qty": 0, "price": price}, expect=201).json()["item"]["id"]


def _order(server, c, lines, **extra):
    r = _post_order(server, c, lines=lines, items="", **extra)
    assert r.status_code == 201, r.text
    return r.json()["order"]


def test_lines_total_counts_only_flowers():
    lines = [{"price": 900, "qty": 10, "kind": "flower"}, {"price": 500, "qty": 2, "kind": "material"}, {"price": 600, "qty": 3}]
    assert rules.lines_total(lines) == 900 * 10 + 600 * 3  # старые строки без kind — цветы
    assert rules.florist_checks({"pack": "", "lines": [{"kind": "flower"}]}) == ["Состав и количество совпадают с заказом", "Цветы свежие, без повреждений"]
    assert len(rules.florist_checks({"pack": "Крафт"})) == 3
    assert len(rules.florist_checks({"pack": "", "lines": [{"kind": "material"}]})) == 3


def test_bulk_receipt_all_or_nothing(server):
    m = new_studio(server)
    a, b = _item(m, "Розы", 0, 900), _item(m, "Тюльпаны", 0, 600)
    r = m.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 25}, {"item_id": b, "qty": 40}],
                                            "new": [{"name": "Лента белая", "unit": "рул", "qty": 3, "price": 0, "kind": "material"}],
                                            "reason": "Накладная №17", "cost": "52000"}, expect=200).json()
    assert r["received"] == 3
    items = {i["name"]: i for i in r["items"]}
    assert (items["Розы"]["qty"], items["Тюльпаны"]["qty"], items["Лента белая"]["qty"]) == (25, 40, 3)
    assert items["Лента белая"]["kind"] == "material"
    moves = m.get("/api/stock/moves").json()["moves"]
    assert sum(1 for x in moves if x["reason"] == "Накладная №17") == 3
    # одна плохая строка — ничего не проведено
    bad = m.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 5}, {"item_id": b, "qty": 0}]})
    assert bad.status_code == 422 and "rows.1" in bad.json()["error"]["fields"]
    assert _qty(m, a) == 25
    # повтор названия — 409, остатки не меняются
    dup = m.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 5}], "new": [{"name": "Тюльпаны", "qty": 1}]})
    assert dup.status_code == 409 and _qty(m, a) == 25
    assert m.post("/api/stock/receive-batch", {"rows": []}).status_code == 422
    # флорист не проводит приход; другая студия не видит чужие позиции
    _, fl = _staff(server, m, "florist")
    assert fl.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 1}]}).status_code == 403
    other = new_studio(server)
    assert other.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 1}]}).status_code == 404
    assert _qty(m, a) == 25


def test_bulk_receipt_parallel_with_assembly(server):
    m = new_studio(server)
    a = _item(m, "Пионы", 10, 2500)
    def go(_):
        return m.post("/api/stock/receive-batch", {"rows": [{"item_id": a, "qty": 2}]}).status_code
    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(go, range(6)))
    assert codes == [200] * 6 and _qty(m, a) == 22


def test_kind_price_and_services_in_order(server):
    m = new_studio(server)
    rose, paper = _item(m, "Розы", 50, 900), _item(m, "Крафт", 20, 500)
    assert m.patch(f"/api/stock/{paper}", {"kind": "material"}, expect=200).json()["item"]["kind"] == "material"
    assert m.patch(f"/api/stock/{paper}", {"kind": "other"}).status_code == 422
    o = _order(server, m, [{"item_id": rose, "qty": 10}, {"item_id": paper, "qty": 1}], price="10000", services="Доставка за город")
    full = m.get(f"/api/orders/{o['id']}").json()["order"]
    assert full["lines_total"] == 9000 and full["services"] == "Доставка за город"
    assert full["price_vs_lines"]["diff"] == 1000
    assert m.patch(f"/api/orders/{o['id']}", {"services": "x" * 201}).status_code == 422


def test_florist_checks_and_card_handoff(server):
    m = new_studio(server)
    _, fl = _staff(server, m, "florist")
    rose = _item(m, "Розы", 50, 900)
    o = _order(server, m, [{"item_id": rose, "qty": 5}], card="С днём рождения!", pack="")
    m.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}").json()["order"]
    assert fo["checks"] == ["Состав и количество совпадают с заказом", "Цветы свежие, без повреждений"]
    fl.post(f"/api/orders/{o['id']}/ack", {"rev": fo["sent_rev"]}, expect=200)
    assert fl.post(f"/api/orders/{o['id']}/complete", {"rev": fo["sent_rev"], "checklist": [True] * 4}).status_code == 422
    fl.post(f"/api/orders/{o['id']}/complete", {"rev": fo["sent_rev"], "checklist": [True, True]}, expect=200)
    # флорист не передаёт курьеру; менеджер — только подтвердив открытку
    assert fl.post(f"/api/orders/{o['id']}/status", {"status": "delivery"}).status_code == 403
    r = m.post(f"/api/orders/{o['id']}/status", {"status": "delivery"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "card_check"
    m.post(f"/api/orders/{o['id']}/status", {"status": "delivery", "card_ok": True}, expect=200)
    ev = m.get(f"/api/orders/{o['id']}").json()["events"]
    assert any("Открытка вложена" in (e["text"] or "") for e in ev)
    # из доставки в выполнен — открытку повторно не спрашиваем
    m.post(f"/api/orders/{o['id']}/status", {"status": "done"}, expect=200)


def test_board_day_after_tomorrow(server):
    m = new_studio(server)
    r = m.get("/api/orders", date="after", expect=200).json()
    assert r["orders"] == [] or all(x["due_date"] == (date.fromisoformat(r["today"]) + timedelta(days=2)).isoformat() for x in r["orders"])
