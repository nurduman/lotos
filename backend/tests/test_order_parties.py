"""Заказчик / получатель / самовывоз / предоплата суммой (миграция 007).

Путаница, которую убираем: в заказе было одно лицо «Клиент» с адресом, а оплата — словом «Предоплата»
без суммы. Теперь заказчик и получатель раздельно, адрес нужен только для доставки, а статус оплаты
сервер выводит из суммы заказа и внесённых денег."""
from datetime import date

import pytest

from app.domain import rules
from tests.test_api import Client, flor, mgr, today  # noqa: F401  (фикстуры)
from tests.test_order_conflicts import new_order

D = date(2026, 3, 1)


@pytest.mark.parametrize("price,paid,expected", [
    (25000, 0, "Не оплачено"), (25000, 1, "Предоплата"), (25000, 10000, "Предоплата"),
    (25000, 24999, "Предоплата"), (25000, 25000, "Оплачено"), (0, 0, "Не оплачено"),
])
def test_pay_status_golden(price, paid, expected):
    assert rules.pay_status(price, paid) == expected


def test_settle_payment_rules():
    c = {"price": 20000, "paid": 5000}
    assert rules.settle_payment(c) == {} and c["pay"] == "Предоплата"
    c = {"price": 20000, "paid": 25000}
    assert rules.settle_payment(c) == {"paid": "Внесено больше суммы заказа"}
    # старый клиент API: статус словом
    c = {"price": 20000, "pay": "Оплачено"}
    rules.settle_payment(c)
    assert c["paid"] == 20000 and c["pay"] == "Оплачено"
    c = {"price": 20000, "pay": "Предоплата"}
    rules.settle_payment(c)
    assert c["paid"] == 0 and c["pay"] == "Предоплата"  # сумма неизвестна — статус не теряем
    # правка суммы пересчитывает статус по уже внесённому
    old = {"price": 20000, "paid": 20000, "pay": "Оплачено"}
    c = {"price": 30000}
    rules.settle_payment(c, old)
    assert c["paid"] == 20000 and c["pay"] == "Предоплата"
    # правка без денежных полей статус не трогает
    c = {"comment": "x"}
    assert rules.settle_payment(c, old) == {} and "pay" not in c


def test_validate_pickup_and_recipient():
    base = {"name": "Аня", "phone": "87011234567", "due_date": D.isoformat(), "due_time": "12:00", "items": "Розы"}
    _, err = rules.validate_order({**base, "addr": ""}, D)
    assert err == {"addr": "Укажите адрес доставки"}
    clean, err = rules.validate_order({**base, "addr": "", "delivery": "pickup"}, D)
    assert not err and clean["addr"] == "" and clean["delivery"] == "pickup"
    _, err = rules.validate_order({**base, "addr": "x", "delivery": "courier"}, D)
    assert "delivery" in err
    clean, err = rules.validate_order({**base, "addr": "x", "recipient_name": " Мама ", "recipient_phone": "8 701 000 00 01"}, D)
    assert not err and clean["recipient_name"] == "Мама" and clean["recipient_phone"] == "+77010000001"
    _, err = rules.validate_order({**base, "addr": "x", "recipient_phone": "123"}, D)
    assert "recipient_phone" in err
    _, err = rules.validate_order({**base, "addr": "x", "pay_method": "Биткоин"}, D)
    assert "pay_method" in err
    # самовывоз: пустой адрес не считается дублем другого самовывоза
    assert rules.find_duplicates({"addr": "", "phone": "+77010000009", "due_time": "12:00"},
                                 [{"addr": "", "phone": "+77010000008", "due_time": "12:00", "status": "new"}]) == []


def test_api_prepayment_flow(server, mgr):
    o = new_order(server, mgr, price=30000, paid=10000, pay_method="Kaspi")
    assert (o["paid"], o["pay"], o["pay_method"]) == (10000, "Предоплата", "Kaspi")
    # доплата остатка — статус «Оплачено» без ручного выбора
    r = mgr.patch(f"/api/orders/{o['id']}", {"paid": 30000, "base_rev": o["rev"]}, expect=200).json()["order"]
    assert r["pay"] == "Оплачено"
    ev = mgr.get(f"/api/orders/{o['id']}").json()["events"][-1]
    assert {c["field"] for c in ev["changes"]} == {"paid", "pay"}
    # нельзя внести больше суммы
    e = mgr.patch(f"/api/orders/{o['id']}", {"paid": 40000}, expect=422).json()["error"]
    assert "paid" in e["fields"]
    assert mgr.post("/api/orders", {**{k: o[k] for k in ("name", "phone", "addr", "due_date", "items")}, "due_time": "09:00",
                                    "price": 1000, "paid": 2000, "confirm_duplicate": True}).status_code == 422


def test_api_pickup_and_recipient_visible_to_roles(server, mgr, flor):
    o = new_order(server, mgr, addr="", delivery="pickup", recipient_name="Жанар", recipient_phone="+77010000077", send=True)
    assert o["delivery"] == "pickup" and o["addr"] == ""
    full = flor.get(f"/api/orders/{o['id']}").json()["order"]
    # флорист видит, что это самовывоз и кому букет, но не телефоны и не деньги
    assert full["delivery"] == "pickup" and full["recipient_name"] == "Жанар"
    for k in ("phone", "recipient_phone", "price", "paid", "pay", "pay_method", "addr"):
        assert k not in full
    # переключить на доставку без адреса нельзя
    e = mgr.patch(f"/api/orders/{o['id']}", {"delivery": "delivery"}, expect=422).json()["error"]
    assert e["fields"] == {"addr": "Укажите адрес доставки"}
    r = mgr.patch(f"/api/orders/{o['id']}", {"delivery": "delivery", "addr": "ул. Новая 1"}, expect=200).json()["order"]
    assert r["delivery"] == "delivery"
    # поиск находит заказ по имени получателя
    found = mgr.get("/api/orders?date=all&q=Жанар").json()["orders"]
    assert any(x["id"] == o["id"] for x in found)


def test_done_order_accepts_payment_only(server, mgr, flor):
    """Долг по выполненному заказу закрывается доплатой; остальные поля закрытого заказа не меняются.
    Финансы: «не оплачено» — это остаток (сумма минус внесённое), а не вся сумма заказа."""
    o = new_order(server, mgr, days=0, price=30000, paid=10000, pay_method="Наличные", send=True)
    flor.post(f"/api/orders/{o['id']}/ack", {"rev": o["sent_rev"]}, expect=200)
    flor.post(f"/api/orders/{o['id']}/complete", {"rev": o["sent_rev"], "checklist": flor.checks(o['id'])}, expect=200)
    mgr.post(f"/api/orders/{o['id']}/status", {"status": "done", "debt_ok": True, "reason": "доплатит позже"}, expect=200)
    d = Client(server)
    d.token = d.post("/api/auth/demo", {"role": "director"}, expect=200).json()["token"]
    row = next(x for x in d.get("/api/fin/overview").json()["unpaid"] if x["id"] == o["id"])
    assert (row["price"], row["paid"], row["due"]) == (30000, 10000, 20000)
    assert mgr.patch(f"/api/orders/{o['id']}", {"comment": "x"}).status_code == 409
    r = mgr.patch(f"/api/orders/{o['id']}", {"paid": 30000}, expect=200).json()["order"]
    assert r["pay"] == "Оплачено" and r["status"] == "done"
    assert all(x["id"] != o["id"] for x in d.get("/api/fin/overview").json()["unpaid"])


def test_payment_is_not_an_order_edit(server, mgr, flor):
    """Отметка оплаты не делает заказ «изменённым» и не просит переслать его флористу."""
    o = new_order(server, mgr, price=20000, send=True)
    flor.post(f"/api/orders/{o['id']}/ack", {"rev": o["sent_rev"]}, expect=200)
    r = mgr.patch(f"/api/orders/{o['id']}", {"paid": 5000, "pay_method": "Kaspi", "base_rev": o["rev"]}, expect=200).json()["order"]
    assert r["pay"] == "Предоплата" and not r["unsent"] and not r["changed"]
    d = mgr.get(f"/api/orders/{o['id']}").json()
    assert d["events"][-1]["kind"] == "payment" and d["unsent_changes"] == []
    assert all(e["kind"] != "payment" for e in flor.get(f"/api/orders/{o['id']}").json()["events"])
    # телефон заказчика флористу тоже не нужен
    r = mgr.patch(f"/api/orders/{o['id']}", {"phone": "+77015550000"}, expect=200).json()["order"]
    assert not r["unsent"]
    # а состав — нужен
    r = mgr.patch(f"/api/orders/{o['id']}", {"items": "Розы 7 шт."}, expect=200).json()["order"]
    assert r["unsent"]
