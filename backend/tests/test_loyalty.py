"""Скидки, бонусы, цена к составу и склад при отмене или правке после сборки (docs/design/LOYALTY_PRICING.md)."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from app.domain import rules
from tests.test_api import Client, new_studio
from tests.test_critical import _moves_sum, _qty, _to_assembly
from tests.test_order_stock_roles import _item, _order, _staff


def test_rules():
    assert rules.bonus_cap(20000, 30) == 6000 and rules.bonus_cap(999, 30) == 299 and rules.bonus_cap(5000, 0) == 0
    assert rules.bonus_accrual(20000, 20000, Decimal("5")) == 1000
    assert rules.bonus_accrual(20000, 4000, "5") == 200            # на долг не начисляем
    assert rules.bonus_accrual(10000, 15000, "5") == 500           # не больше суммы заказа
    assert rules.bonus_accrual(999, 999, "2.5") == 24              # вниз до тенге
    assert rules.bonus_accrual(10000, 10000, 0) == 0
    assert rules.price_vs_lines(18000, 20000) == {"diff": -2000, "pct": -10.0}
    assert rules.price_vs_lines(23500, 20000) == {"diff": 3500, "pct": 17.5}
    assert rules.price_vs_lines(5000, 0) is None
    assert rules.pct_field("2,5", 30) == Decimal("2.5") and rules.pct_field("31", 30) is None and rules.pct_field("1.25", 30) is None
    assert rules.pct_field("abc", 30) is None and rules.int_field("-1", 0, 10) is None and rules.int_field("1 000", 0, 5000) == 1000


def _done(server, d, o):
    _, fl = _staff(server, d, "florist")
    if o["status"] == "new":
        rev = _to_assembly(d, fl, o["id"])
        fl.post(f"/api/orders/{o['id']}/complete", {"rev": rev, "checklist": fl.checks(o['id'])}, expect=200)
    return d.post(f"/api/orders/{o['id']}/status", {"status": "done", "debt_ok": True, "reason": "доплатит позже"}, expect=200).json()["order"]


def _bal(d, o):
    return d.get(f"/api/clients/{o['client_id']}/profile", expect=200).json()["loyalty"]["bonus"]


def test_settings_and_access(server):
    d = new_studio(server)
    _, m = _staff(server, d, "manager")
    assert d.get("/api/loyalty", expect=200).json() == {"cashback_pct": 0.0, "bonus_max_pct": 30, "enabled": False}  # по умолчанию выключено
    m.put = lambda p, j, **kw: m.call("PUT", p, json=j, **kw)
    d.put = lambda p, j, **kw: d.call("PUT", p, json=j, **kw)
    m.put("/api/settings/loyalty", {"cashback_pct": 5, "bonus_max_pct": 30}, expect=403)
    r = d.put("/api/settings/loyalty", {"cashback_pct": "31", "bonus_max_pct": 101}, expect=422).json()
    assert r["error"]["fields"].keys() == {"cashback_pct", "bonus_max_pct"}
    assert d.put("/api/settings/loyalty", {"cashback_pct": "2,5", "bonus_max_pct": 50}, expect=200).json() == {"cashback_pct": 2.5, "bonus_max_pct": 50, "enabled": True}
    # демо-студию общими правилами не меняем
    demo_dir = Client(server)
    demo_dir.token = demo_dir.post("/api/auth/demo", {"role": "director"}, expect=200).json()["token"]
    assert demo_dir.call("PUT", "/api/settings/loyalty", json={"cashback_pct": 1, "bonus_max_pct": 1}).status_code == 403
    _, fl = _staff(server, d, "florist")
    fl.get("/api/loyalty", expect=403)


def test_bonus_accrual_redeem_refund_and_cap(server):
    d = new_studio(server)
    d.call("PUT", "/api/settings/loyalty", json={"cashback_pct": 5, "bonus_max_pct": 30}, expect=200)
    phone = "+77071234567"
    a = _order(server, d, items="Розы 25", price=20000, paid=20000, phone=phone, name="Асель").json()["order"]
    a = _done(server, d, a)
    assert a["bonus_accrued"] == 1000 and _bal(d, a) == 1000
    lk = d.get("/api/client-lookup", phone="8 707 123 45 67", expect=200).json()
    assert lk["client"]["bonus"] == 1000 and lk["client"]["name"] == "Асель" and lk["loyalty"]["bonus_max_pct"] == 30
    assert d.get("/api/client-lookup", phone="+77070000000", expect=200).json()["client"] is None
    # оплата бонусами: сумма заказа — уже к оплате, бонусы — отдельно
    b = _order(server, d, items="Пионы", price=9000, bonus_used=1000, phone=phone, name="Асель", confirm_duplicate=True)
    assert b.status_code == 201, b.text
    b = b.json()["order"]
    assert b["bonus_used"] == 1000 and b["price"] == 9000 and _bal(d, a) == 0
    assert _order(server, d, items="Тюльпаны", price=5000, bonus_used=1, phone=phone, name="Асель", confirm_duplicate=True).status_code == 422
    # вернуть бонусы (поставить 0) и снова списать
    d.patch(f"/api/orders/{b['id']}", {"bonus_used": 0}, expect=200)
    assert _bal(d, a) == 1000
    d.patch(f"/api/orders/{b['id']}", {"bonus_used": 700}, expect=200)
    assert _bal(d, a) == 300
    # потолок: не больше 30 % цены продажи (сумма + бонусы)
    r = d.patch(f"/api/orders/{b['id']}", {"bonus_used": 1000, "price": 1000})
    assert r.status_code == 422 and "bonus_used" in r.json()["error"]["fields"]
    r = d.patch(f"/api/orders/{b['id']}", {"price": 1000})   # уменьшили сумму — оплаченные бонусы уже больше потолка
    assert r.status_code == 422 and "bonus_used" in r.json()["error"]["fields"]
    # телефон с бонусами не меняется молча
    assert d.patch(f"/api/orders/{b['id']}", {"phone": "+77075550000"}).status_code == 422
    # отмена: бонусы обратно, сумма снова полная
    c = d.post(f"/api/orders/{b['id']}/status", {"status": "cancelled", "reason": "передумали"}, expect=200).json()["order"]
    assert (c["bonus_used"], c["price"]) == (0, 9700) and _bal(d, a) == 1000
    moves = d.get(f"/api/clients/{a['client_id']}/profile", expect=200).json()["loyalty"]["moves"]
    assert sum(m["delta"] for m in moves) == 1000 and {m["kind"] for m in moves} == {"accrue", "redeem", "refund"}
    # частичная оплата: бонус от полученного, доплата — доначисление, исправление вниз — списание разницы
    p = _order(server, d, items="Хризантемы", price=10000, paid=4000, phone=phone, name="Асель", confirm_duplicate=True).json()["order"]
    p = _done(server, d, p)
    assert p["bonus_accrued"] == 200
    assert d.patch(f"/api/orders/{p['id']}", {"paid": 10000}, expect=200).json()["order"]["bonus_accrued"] == 500
    assert d.patch(f"/api/orders/{p['id']}", {"paid": 8000}, expect=200).json()["order"]["bonus_accrued"] == 400
    assert _bal(d, a) == 1400


def test_parallel_redeem_cannot_overspend(server):
    d = new_studio(server)
    d.call("PUT", "/api/settings/loyalty", json={"cashback_pct": 10, "bonus_max_pct": 100}, expect=200)
    phone = "+77079998877"
    a = _done(server, d, _order(server, d, items="Розы", price=10000, paid=10000, phone=phone, name="Ерлан").json()["order"])
    assert _bal(d, a) == 1000
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda i: _order(server, d, items=f"Букет {i}", price=1000, bonus_used=1000, phone=phone, name="Ерлан", confirm_duplicate=True), range(4)))
    assert sorted(r.status_code for r in rs) == [201, 422, 422, 422], [r.text[:100] for r in rs]
    assert _bal(d, a) == 0


def test_discount_manual_bonus_and_isolation(server):
    d = new_studio(server)
    _, m = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    o = _order(server, d, items="Розы", price=5000, phone="+77015554433", name="Гаухар").json()["order"]
    cid = o["client_id"]
    m.call("PUT", f"/api/clients/{cid}/discount", json={"discount_pct": 10}, expect=200)
    assert m.call("PUT", f"/api/clients/{cid}/discount", json={"discount_pct": 60}).status_code == 422
    fl.call("PUT", f"/api/clients/{cid}/discount", json={"discount_pct": 5}, expect=403)
    assert d.get("/api/client-lookup", phone="+77015554433", expect=200).json()["client"]["discount_pct"] == 10
    # ручные бонусы — только директор и с причиной
    m.post(f"/api/clients/{cid}/bonus", {"delta": 500, "note": "день рождения"}, expect=403)
    assert d.post(f"/api/clients/{cid}/bonus", {"delta": 500}, expect=422).json()["error"]["fields"].keys() == {"note"}
    assert d.post(f"/api/clients/{cid}/bonus", {"delta": 500, "note": "День рождения"}, expect=200).json()["bonus"] == 500
    assert d.post(f"/api/clients/{cid}/bonus", {"delta": -600, "note": "ошибка"}).status_code == 422
    # другая студия не видит клиента, его бонусы и скидку
    other = new_studio(server)
    other.post(f"/api/clients/{cid}/bonus", {"delta": 100, "note": "чужой"}, expect=404)
    assert other.call("PUT", f"/api/clients/{cid}/discount", json={"discount_pct": 1}).status_code == 404
    assert other.get("/api/client-lookup", phone="+77015554433", expect=200).json()["client"] is None
    # флорист не видит бонусов в заказе
    d.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}", expect=200).json()["order"]
    assert "bonus_used" not in fo and "bonus_accrued" not in fo and "price_vs_lines" not in fo


def test_price_vs_lines_in_order(server):
    d = new_studio(server)
    rose = _item(d, "Роза", 50, 1000)
    o = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 20}], price=18000).json()["order"]
    assert o["lines_total"] == 20000 and o["price_vs_lines"] == {"diff": -2000, "pct": -10.0}
    o = d.patch(f"/api/orders/{o['id']}", {"price": 23000}, expect=200).json()["order"]
    assert o["price_vs_lines"] == {"diff": 3000, "pct": 15.0}


def test_stock_returns_on_cancel_and_reconciles_after_assembly(server):
    d = new_studio(server)
    _, fl = _staff(server, d, "florist")
    rose, tape = _item(d, "Роза", 20, 1000), _item(d, "Лента", 5, 200, "рул")
    o = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 10}, {"item_id": tape["id"], "qty": 1}], price=11000).json()["order"]
    rev = _to_assembly(d, fl, o["id"])
    fl.post(f"/api/orders/{o['id']}/complete", {"rev": rev, "checklist": fl.checks(o['id'])}, expect=200)
    assert (_qty(d, rose["id"]), _qty(d, tape["id"])) == (10, 4)
    # добавили роз и убрали ленту — досписано 5, лента вернулась
    d.patch(f"/api/orders/{o['id']}", {"lines": [{"item_id": rose["id"], "qty": 15}]}, expect=200)
    assert (_qty(d, rose["id"]), _qty(d, tape["id"])) == (5, 5)
    # хотели больше, чем есть: списано сколько есть, нехватка в журнале заказа
    d.patch(f"/api/orders/{o['id']}", {"lines": [{"item_id": rose["id"], "qty": 25}]}, expect=200)
    assert _qty(d, rose["id"]) == 0
    ev = [e["text"] for e in d.get(f"/api/orders/{o['id']}", expect=200).json()["events"] if e["kind"] == "stock"]
    assert any("не хватило" in t and "Роза — не хватило 5" in t for t in ev), ev
    # отмена — всё списанное по заказу (20) возвращается
    c = d.post(f"/api/orders/{o['id']}/status", {"status": "cancelled", "reason": "отказ"}, expect=200).json()["order"]
    assert _qty(d, rose["id"]) == 20 and _qty(d, tape["id"]) == 5 and c["stock_done"] is False
    assert 20 + _moves_sum(d, "Роза") == 20 and 5 + _moves_sum(d, "Лента") == 5
    # возобновили и снова собрали — снова списано; отмена без возврата (цветы испорчены) — остаток не меняется
    d.post(f"/api/orders/{o['id']}/status", {"status": "new"}, expect=200)
    d.patch(f"/api/orders/{o['id']}", {"lines": [{"item_id": rose["id"], "qty": 3}]}, expect=200)
    rev = _to_assembly(d, fl, o["id"])
    fl.post(f"/api/orders/{o['id']}/complete", {"rev": rev, "checklist": fl.checks(o['id'])}, expect=200)
    assert _qty(d, rose["id"]) == 17
    d.post(f"/api/orders/{o['id']}/status", {"status": "cancelled", "return_stock": False}, expect=200)
    assert _qty(d, rose["id"]) == 17
