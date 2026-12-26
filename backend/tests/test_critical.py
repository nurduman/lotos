"""Критичные инварианты: склад, оплата, деньги в отчётах, повторы и гонки.
Каждый тест — «что не должно случиться никогда», проверено параллельными запросами, как в пиковый день."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from tests.test_api import Client, new_studio, today
from tests.test_order_stock_roles import _item, _order, _staff


def _par(fn, n):
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(fn, range(n)))


def _qty(c, item_id):
    return next(x for x in c.get("/api/stock", expect=200).json()["items"] if x["id"] == item_id)["qty"]


def _moves_sum(c, name):
    return sum(m["delta"] for m in c.get("/api/stock/moves", expect=200).json()["moves"] if m["item"] == name)


def _to_assembly(d, fl, oid):
    d.post(f"/api/orders/{oid}/send", {}, expect=200)
    o = fl.get(f"/api/orders/{oid}", expect=200).json()["order"]
    fl.post(f"/api/orders/{oid}/ack", {"rev": o["sent_rev"]}, expect=200)
    return o["sent_rev"]


def test_stock_never_negative_and_matches_journal(server):
    """Параллельные ручные списания: остаток не уходит в минус, журнал движений сходится с остатком."""
    d = new_studio(server)
    it = _item(d, "Роза", 10, 1000)
    rs = _par(lambda i: d.post(f"/api/stock/{it['id']}/writeoff", {"qty": 3, "reason": f"брак {i}"}), 8)
    codes = sorted(r.status_code for r in rs)
    assert codes.count(200) == 3 and codes.count(409) == 5, codes
    assert _qty(d, it["id"]) == 1
    assert 10 + _moves_sum(d, "Роза") == 1
    # приход параллельно — ничего не теряется
    _par(lambda i: d.post(f"/api/stock/{it['id']}/receive", {"qty": 5, "reason": "Поставка"}, expect=200), 6)
    assert _qty(d, it["id"]) == 31 and 10 + _moves_sum(d, "Роза") == 31


def test_parallel_assembly_writes_off_exactly_once_and_reports_shortage(server):
    """Два букета из одной позиции собраны одновременно: списано не больше, чем было, нехватка записана в заказ.
    Двойное нажатие «Букет собран» не списывает дважды."""
    d = new_studio(server)
    _, fl = _staff(server, d, "florist")
    it = _item(d, "Пион", 10, 2000)
    orders = [_order(server, d, items="", lines=[{"item_id": it["id"], "qty": 8}], price=16000, confirm_duplicate=True).json()["order"] for _ in range(2)]
    revs = [_to_assembly(d, fl, o["id"]) for o in orders]
    done = lambda i: fl.post(f"/api/orders/{orders[i % 2]['id']}/complete", {"rev": revs[i % 2], "checklist": fl.checks(orders[i % 2]['id'])})
    rs = _par(done, 4)  # каждый заказ — дважды, параллельно
    assert sorted(r.status_code for r in rs) == [200, 200, 409, 409], [r.text[:120] for r in rs]
    assert _qty(d, it["id"]) == 0
    assert 10 + _moves_sum(d, "Пион") == 0  # списано ровно 10, не 16 и не 8
    texts = [e["text"] for o in orders for e in d.get(f"/api/orders/{o['id']}", expect=200).json()["events"] if e["kind"] == "complete"]
    assert len(texts) == 2 and sum("не хватило 6" in t for t in texts) == 1, texts


def test_payment_invariants(server):
    """Внесено не больше суммы; статус оплаты всегда следует из суммы и внесённого; уменьшить сумму ниже внесённого нельзя."""
    d = new_studio(server)
    o = _order(server, d, items="Розы 15", price=20000, paid=5000, pay_method="Kaspi").json()["order"]
    assert (o["paid"], o["pay"]) == (5000, "Предоплата")
    assert d.patch(f"/api/orders/{o['id']}", {"paid": 25000}).status_code == 422
    assert d.patch(f"/api/orders/{o['id']}", {"price": 4000}).status_code == 422
    assert d.patch(f"/api/orders/{o['id']}", {"paid": -1}).status_code == 422
    assert d.patch(f"/api/orders/{o['id']}", {"price": "20 000.5"}).status_code == 422
    o = d.patch(f"/api/orders/{o['id']}", {"paid": 20000}, expect=200).json()["order"]
    assert o["pay"] == "Оплачено"
    o = d.patch(f"/api/orders/{o['id']}", {"price": 26000}, expect=200).json()["order"]  # добавили к заказу — снова доплата
    assert (o["paid"], o["pay"]) == (20000, "Предоплата")
    o = d.patch(f"/api/orders/{o['id']}", {"pay": "Оплачено"}, expect=200).json()["order"]  # старый клиент API
    assert o["paid"] == 26000
    assert d.post("/api/orders", {"name": "Тест", "phone": "+77020000000", "addr": "Абая 1", "due_date": today(server).isoformat(),
                                  "items": "Розы", "price": 1000, "paid": 2000}).status_code == 422


def test_parallel_payments_do_not_overwrite_each_other(server):
    """Два менеджера одновременно отмечают оплату по одной версии заказа: второй получает «заказ изменили», а не тихую перезапись."""
    d = new_studio(server)
    m2 = _staff(server, d, "manager")[1]
    o = _order(server, d, items="Розы 9", price=15000).json()["order"]
    rs = _par(lambda i: (d, m2)[i].patch(f"/api/orders/{o['id']}", {"paid": (5000, 15000)[i], "base_rev": o["rev"]}), 2)
    assert sorted(r.status_code for r in rs) == [200, 409], [r.text[:120] for r in rs]
    final = d.get(f"/api/orders/{o['id']}", expect=200).json()["order"]
    winner = next(r for r in rs if r.status_code == 200).json()["order"]
    assert final["paid"] == winner["paid"] and final["pay"] == winner["pay"]


def test_order_create_retries_and_numbers(server):
    """Двойной клик/повтор после обрыва — один заказ. Параллельные заказы — номера без пропусков и повторов."""
    d = new_studio(server)
    fid = str(uuid.uuid4())
    body = {"name": "Айгерим", "phone": "+77011112233", "addr": "Абая 5", "due_date": (today(server) + timedelta(days=2)).isoformat(),
            "due_time": "12:00", "channel": "WhatsApp", "items": "Тюльпаны 25", "price": 12000, "form_id": fid}
    rs = _par(lambda i: d.post("/api/orders", body), 5)
    assert sorted(r.status_code for r in rs) == [200, 200, 200, 200, 201], [r.text[:150] for r in rs]
    assert len({r.json()["order"]["id"] for r in rs}) == 1
    rs = _par(lambda i: _order(server, d, items=f"Букет {i}", price=1000, confirm_duplicate=True), 12)
    assert all(r.status_code == 201 for r in rs), [r.text[:100] for r in rs if r.status_code != 201]
    nums = sorted(r.json()["order"]["number"] for r in rs)
    assert len(set(nums)) == 12 and nums[-1] - nums[0] == 11


def test_finance_counts_money_from_orders_exactly(server):
    """Выручка = сумма выполненных заказов; отменённые и незавершённые не входят; долг = сумма минус внесённое."""
    d = new_studio(server)
    day = today(server).isoformat()
    mk = lambda price, paid: _order(server, d, items="Розы", price=price, paid=paid, due_date=day, confirm_duplicate=True).json()["order"]
    a, b, c, e = mk(10000, 10000), mk(25000, 5000), mk(7000, 0), mk(9000, 9000)

    def finish(o):
        _, fl = _staff(server, d, "florist")
        rev = _to_assembly(d, fl, o["id"])
        fl.post(f"/api/orders/{o['id']}/complete", {"rev": rev, "checklist": fl.checks(o['id'])}, expect=200)
        d.post(f"/api/orders/{o['id']}/status", {"status": "done", "debt_ok": True, "reason": "доплатит позже"}, expect=200)
    for o in (a, b):
        finish(o)
    d.post(f"/api/orders/{e['id']}/status", {"status": "cancelled", "reason": "клиент отказался"}, expect=200)
    ov = d.get("/api/fin/overview", expect=200).json()
    rev = next(x for x in ov["days"] if x["day"] == day)
    assert (rev["revenue"], rev["orders"]) == (35000, 2)  # c — ещё не выполнен, e — отменён
    assert ov["pipeline"]["amount"] == 7000
    unpaid = {x["number"]: x["due"] for x in ov["unpaid"]}
    assert unpaid == {b["number"]: 20000}
    # профиль клиента: отменённый не считается ни в сумме, ни в долге
    st = d.get(f"/api/clients/{b['client_id']}/profile", expect=200).json()["stats"]
    assert (st["total"], st["unpaid"]) == (25000, 20000)
