"""Остатки этапа 3: дата накладной, отмена накладной директором (PRD-1), отчёт «Потери» и горизонт резерва (PRD-2)."""
import uuid
from datetime import timedelta

from tests.test_api import new_studio, today
from tests.test_order_stock_roles import _item, _order, _staff
from tests.test_stock_docs import _expenses, _stock


def _receive(c, rows, **kw):
    return c.post("/api/stock/receive-batch", {"idem": uuid.uuid4().hex, "rows": rows, **kw})


def test_doc_date_dates_the_expense(server):
    d = new_studio(server)
    t = today(server)
    rose = _item(d, "Розы", 0, 900)
    y = (t - timedelta(days=3)).isoformat()
    r = _receive(d, [{"item_id": rose["id"], "qty": 10, "cost": 500}], number="5", doc_date=y)
    assert r.status_code == 200, r.text
    assert _expenses(d, y[:7])[0]["day"] == y  # месяц накладной: в первые дни месяца это прошлый месяц
    assert d.get("/api/stock/docs").json()["docs"][0]["doc_date"] == y
    # без даты — сегодня; будущее и слишком старое — ошибка у поля
    _receive(d, [{"item_id": rose["id"], "qty": 1, "cost": 500}]).raise_for_status()
    assert d.get("/api/stock/docs").json()["docs"][0]["doc_date"] == t.isoformat()
    for bad in ((t + timedelta(days=1)).isoformat(), (t - timedelta(days=61)).isoformat(), "вчера"):
        e = _receive(d, [{"item_id": rose["id"], "qty": 1}], doc_date=bad)
        assert e.status_code == 422 and "doc_date" in e.json()["error"]["fields"], bad
    assert _stock(d)["Розы"]["qty"] == 11


def test_cancel_receipt(server):
    d = new_studio(server)
    rose, peony = _item(d, "Розы", 5, 900), _item(d, "Пионы", 0, 2500)
    r = _receive(d, [{"item_id": rose["id"], "qty": 20, "cost": 500}, {"item_id": peony["id"], "qty": 10, "cost": 1500}], number="9", account="Kaspi").json()
    doc = r["doc_id"]
    assert _expenses(d)[0]["amount"] == 20 * 500 + 10 * 1500
    _, mg = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    assert mg.post(f"/api/stock/docs/{doc}/cancel", {"reason": "ошибка"}).status_code == 403
    assert fl.post(f"/api/stock/docs/{doc}/cancel", {"reason": "ошибка"}).status_code == 403
    assert new_studio(server).post(f"/api/stock/docs/{doc}/cancel", {"reason": "x"}).status_code == 404
    assert d.post(f"/api/stock/docs/{doc}/cancel", {"reason": " "}).status_code == 422
    # часть пионов уже ушла — отменить нельзя, ничего не изменилось
    d.post(f"/api/stock/{peony['id']}/writeoff", {"qty": 3, "reason": "Увяли"}, expect=200)
    e = d.post(f"/api/stock/docs/{doc}/cancel", {"reason": "ошибка"})
    assert e.status_code == 409 and "Пионы: пришло 10, на складе 7" in e.json()["error"]["message"]
    assert _stock(d)["Розы"]["qty"] == 25 and len(_expenses(d)) == 1
    # вернули пионы — отмена проходит: остатки назад, расхода нет, документ помечен
    d.post(f"/api/stock/{peony['id']}/receive", {"qty": 3, "reason": "нашлись"}, expect=200)
    ok = d.post(f"/api/stock/docs/{doc}/cancel", {"reason": "Поставщик привёз не то"}, expect=200).json()
    assert (ok["returned"], ok["expense_removed"]) == (2, 25000)
    s = _stock(d)
    assert (s["Розы"]["qty"], s["Пионы"]["qty"]) == (5, 0)
    assert _expenses(d) == []
    j = d.get("/api/stock/docs").json()["docs"][0]
    assert j["cancelled_at"] and j["cancel_reason"] == "Поставщик привёз не то"
    assert d.post(f"/api/stock/docs/{doc}/cancel", {"reason": "ещё"}).status_code == 409
    # отмена — не «потеря»
    assert {g["reason"] for g in d.get("/api/stock/losses").json()["groups"]} == {"Увяли"}
    # акт списания отменить нельзя
    wo = d.post("/api/stock/writeoff-batch", {"reason": "Брак", "rows": [{"item_id": rose["id"], "qty": 1}], "idem": uuid.uuid4().hex}, expect=200).json()
    assert d.post(f"/api/stock/docs/{wo['doc_id']}/cancel", {"reason": "x"}).status_code == 409


def test_losses_report(server):
    d = new_studio(server)
    t = today(server)
    rose, tulip = _item(d, "Розы", 0, 900), _item(d, "Тюльпаны", 0, 600)
    _receive(d, [{"item_id": rose["id"], "qty": 50, "cost": 400}, {"item_id": tulip["id"], "qty": 30, "cost": 250}]).raise_for_status()
    for reason, rows in (("Увяли", [(rose, 5), (tulip, 4)]), ("Брак", [(rose, 2)]), ("Увяли", [(rose, 1)])):
        d.post("/api/stock/writeoff-batch", {"reason": reason, "idem": uuid.uuid4().hex,
                                              "rows": [{"item_id": i["id"], "qty": q} for i, q in rows]}, expect=200)
    # списание в заказе — не потеря
    _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 3}], price=5000)
    r = d.get(f"/api/stock/losses?month={t.strftime('%Y-%m')}", expect=200).json()
    g = {x["reason"]: x for x in r["groups"]}
    assert set(g) == {"Увяли", "Брак"}
    assert g["Увяли"]["amount"] == 6 * 400 + 4 * 250 and g["Брак"]["amount"] == 2 * 400
    assert r["total"] == 3400 + 800 and r["groups"][0]["reason"] == "Увяли" and not r["estimated"]
    assert {(i["name"], i["qty"]) for i in g["Увяли"]["items"]} == {("Розы", 6), ("Тюльпаны", 4)}
    # прошлый месяц пуст; формат месяца; роли
    prev = (t.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    assert d.get(f"/api/stock/losses?month={prev}").json()["groups"] == []
    assert d.get("/api/stock/losses?month=2026-13").status_code == 422
    _, mg = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    assert mg.get("/api/stock/losses").status_code == 200
    assert fl.get("/api/stock/losses").status_code == 403
    assert new_studio(server).get("/api/stock/losses").json()["total"] == 0


def test_reserve_horizon(server):
    d = new_studio(server)
    t = today(server)
    rose = _item(d, "Розы", 100, 900)
    for days, q in ((1, 10), (5, 20), (20, 30)):
        _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": q}], price=q * 900, due_date=(t + timedelta(days=days)).isoformat(),
               confirm_duplicate=True).raise_for_status()
    assert _stock(d)["Розы"]["reserved"] == 60  # по умолчанию — все открытые заказы
    _, mg = _staff(server, d, "manager")
    assert mg.patch("/api/settings/stock", {"reserve_days": 7}).status_code == 403
    for bad in (0, 61, "7", True):
        assert d.patch("/api/settings/stock", {"reserve_days": bad}).status_code == 422
    assert d.patch("/api/settings/stock", {"reserve_days": 7}, expect=200).json() == {"allow_negative": False, "reserve_days": 7}
    st = d.get("/api/stock").json()
    assert st["reserve_days"] == 7 and _stock(d)["Розы"]["reserved"] == 30 and _stock(d)["Розы"]["free"] == 70
    d.patch("/api/settings/stock", {"reserve_days": None}, expect=200)
    assert _stock(d)["Розы"]["reserved"] == 60
    # настройка минуса не сбрасывает горизонт и наоборот
    d.patch("/api/settings/stock", {"reserve_days": 3}, expect=200)
    assert d.patch("/api/settings/stock", {"allow_negative": True}, expect=200).json() == {"allow_negative": True, "reserve_days": 3}
