"""Этап 3: накладная с закупочной и продажной ценой (PRD-1), акт списания, резерв и минус по складу (PRD-2)."""
import uuid

from tests.test_api import new_studio
from tests.test_critical import _qty
from tests.test_order_stock_roles import _item, _order, _staff


def _stock(c):
    return {i["name"]: i for i in c.get("/api/stock").json()["items"]}


def _expenses(c, month=None):
    q = {"kind": "expense", **({"month": month} if month else {})}
    return [e for e in c.get("/api/fin/entries", **q).json()["entries"] if e["source"] == "stock"]


def test_receipt_rows_with_cost_and_sale_price(server):
    d = new_studio(server)
    peony, rose = _item(d, "Пионы", 0, 2500), _item(d, "Розы", 10, 900)
    r = d.post("/api/stock/receive-batch", {
        "number": "17", "supplier": "Голландия", "account": "Kaspi", "doc_total": "178800", "idem": uuid.uuid4().hex,
        "rows": [{"item_id": peony["id"], "qty": 50, "cost": "1200"},              # продажная цена не меняется
                 {"item_id": rose["id"], "qty": 140, "cost": 840, "price": "1000"}],  # новая продажная цена
        "new": [{"name": "Эвкалипт", "qty": 4, "cost": 300, "price": 700}]}, expect=200).json()
    assert r["total"] == 50 * 1200 + 140 * 840 + 4 * 300 == 178800
    s = _stock(d)
    assert (s["Пионы"]["qty"], s["Пионы"]["price"], s["Пионы"]["last_cost"]) == (50, 2500, 1200)
    assert (s["Розы"]["qty"], s["Розы"]["price"], s["Розы"]["last_cost"]) == (150, 1000, 840)
    assert (s["Эвкалипт"]["qty"], s["Эвкалипт"]["price"], s["Эвкалипт"]["last_cost"]) == (4, 700, 300)
    # одна операция расхода на итог, со способом оплаты и ссылкой на накладную
    ent = _expenses(d)
    assert len(ent) == 1 and ent[0]["amount"] == 178800 and ent[0]["account"] == "Kaspi"
    docs = d.get("/api/stock/docs").json()["docs"]
    assert docs[0]["kind"] == "receipt" and docs[0]["number"] == "17" and docs[0]["supplier"] == "Голландия"
    assert (docs[0]["total"], docs[0]["doc_total"], docs[0]["lines"]) == (178800, 178800, 3)
    moves = d.get("/api/stock/moves").json()["moves"]
    assert sum(1 for m in moves if m["reason"] == "Накладная №17, Голландия") == 3
    # флорист не видит цен продажи и закупки и журнала накладных
    _, fl = _staff(server, d, "florist")
    fi = fl.get("/api/stock").json()["items"][0]
    assert "price" not in fi and "last_cost" not in fi and "qty" in fi
    assert fl.get("/api/stock/docs").status_code == 403


def test_receipt_total_check_and_idempotency(server):
    d = new_studio(server)
    a = _item(d, "Тюльпаны", 0, 600)
    body = {"rows": [{"item_id": a["id"], "qty": 10, "cost": 250}], "doc_total": 2000, "idem": "k" + uuid.uuid4().hex}
    bad = d.post("/api/stock/receive-batch", body)
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "doc_mismatch"
    assert bad.json()["error"]["diff"] == 500 and _qty(d, a["id"]) == 0 and not _expenses(d)
    # подтвердили расхождение — проведено; повтор с тем же ключом не проводит второй раз
    d.post("/api/stock/receive-batch", {**body, "doc_ok": True}, expect=200)
    again = d.post("/api/stock/receive-batch", {**body, "doc_ok": True}, expect=200).json()
    assert again["duplicate"] is True and _qty(d, a["id"]) == 10 and len(_expenses(d)) == 1
    # проверка ввода: цена — целое неотрицательное, неверный способ оплаты и ключ
    assert d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 1, "cost": "-5"}]}).status_code == 422
    assert d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 1, "price": "abc"}]}).status_code == 422
    assert d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 1}], "account": "Биткоин"}).status_code == 422
    assert d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 1}], "idem": "x';--"}).status_code == 422
    big = d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 100000, "cost": 10_000_000}]})
    assert big.status_code == 422 and _qty(d, a["id"]) == 10
    # без цен в строках — сумма документа одним расходом, как раньше
    d.post("/api/stock/receive-batch", {"rows": [{"item_id": a["id"], "qty": 1}], "cost": "5 000"}, expect=200)
    assert sorted(e["amount"] for e in _expenses(d)) == [2500, 5000]


def test_writeoff_act_all_or_nothing(server):
    d = new_studio(server)
    rose, euc = _item(d, "Розы", 200, 900), _item(d, "Эвкалипт", 40, 500)
    d.post("/api/stock/receive-batch", {"rows": [{"item_id": rose["id"], "qty": 1, "cost": 400}]}, expect=200)  # закупка для суммы потерь
    _, fl = _staff(server, d, "florist")
    assert fl.post("/api/stock/writeoff-batch", {"rows": [{"item_id": rose["id"], "qty": 5}]}).status_code == 422  # без причины
    bad = fl.post("/api/stock/writeoff-batch", {"reason": "Увяли", "rows": [{"item_id": rose["id"], "qty": 50}, {"item_id": euc["id"], "qty": 41}]})
    assert bad.status_code == 422 and list(bad.json()["error"]["fields"]) == ["rows.1"]
    assert _qty(d, rose["id"]) == 201 and _qty(d, euc["id"]) == 40  # ничего не списано
    key = uuid.uuid4().hex
    r = fl.post("/api/stock/writeoff-batch", {"reason": "Увяли", "note": "жара", "idem": key,
                                              "rows": [{"item_id": rose["id"], "qty": 50}, {"item_id": euc["id"], "qty": 5}]}, expect=200).json()
    assert r["written_off"] == 2 and "loss" not in r  # флористу ни суммы потерь, ни цен
    assert all("price" not in i and "last_cost" not in i for i in r["items"])
    assert fl.post("/api/stock/writeoff-batch", {"reason": "Увяли", "idem": key, "rows": [{"item_id": rose["id"], "qty": 50}]}, expect=200).json()["duplicate"]
    assert _qty(d, rose["id"]) == 151 and _qty(d, euc["id"]) == 35
    moves = d.get("/api/stock/moves").json()["moves"]
    assert sum(1 for m in moves if m["reason"] == "Акт списания: Увяли (жара)") == 2
    doc = d.get("/api/stock/docs").json()["docs"][0]
    assert (doc["kind"], doc["lines"], doc["total"]) == ("writeoff", 2, 50 * 400)  # у эвкалипта закупка неизвестна — 0
    r = d.post("/api/stock/writeoff-batch", {"reason": "Брак", "rows": [{"item_id": rose["id"], "qty": 1}]}, expect=200).json()
    assert r["loss"] == 400 and _qty(d, rose["id"]) == 150
    other = new_studio(server)
    assert other.post("/api/stock/writeoff-batch", {"reason": "Увяли", "rows": [{"item_id": rose["id"], "qty": 1}]}).status_code == 404
    assert _qty(d, rose["id"]) == 150


def test_reserve_and_free(server):
    d = new_studio(server)
    peony = _item(d, "Пионы", 40, 2500)
    o1 = _order(server, d, items="", lines=[{"item_id": peony["id"], "qty": 15}], price=40000).json()["order"]
    _order(server, d, items="", lines=[{"item_id": peony["id"], "qty": 13}], price=35000)
    p = _stock(d)["Пионы"]
    assert (p["qty"], p["reserved"], p["free"]) == (40, 28, 12)
    # собранный заказ списан со склада — из резерва уходит
    d.post(f"/api/orders/{o1['id']}/status", {"status": "ready"}, expect=200)
    p = _stock(d)["Пионы"]
    assert (p["qty"], p["reserved"], p["free"]) == (25, 13, 12)
    # резерв другой студии не виден и не смешивается
    other = new_studio(server)
    assert _item(other, "Пионы", 5, 100) and _stock(other)["Пионы"]["reserved"] == 0


def test_negative_stock_setting(server):
    d = new_studio(server)
    rose = _item(d, "Розы", 0, 900)
    _, mg = _staff(server, d, "manager")
    assert mg.patch("/api/settings/stock", {"allow_negative": True}).status_code == 403
    assert d.patch("/api/settings/stock", {"allow_negative": "yes"}).status_code == 422
    # по умолчанию выключено: сборка списывает сколько есть, ручное списание в минус — нельзя
    assert d.get("/api/stock").json()["allow_negative"] is False
    assert d.post(f"/api/stock/{rose['id']}/writeoff", {"qty": 1, "reason": "Брак"}).status_code == 409
    o = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 15}], price=15000).json()["order"]
    d.post(f"/api/orders/{o['id']}/status", {"status": "ready"}, expect=200)
    assert _qty(d, rose["id"]) == 0
    # включили: продажа раньше накладной уводит в минус, накладная гасит
    d.patch("/api/settings/stock", {"allow_negative": True}, expect=200)
    o = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 15}], price=15000).json()["order"]
    r = d.post(f"/api/orders/{o['id']}/status", {"status": "ready"}, expect=200).json()["order"]
    assert _qty(d, rose["id"]) == -15
    ev = d.get(f"/api/orders/{o['id']}").json()["events"]
    assert any("ушло в минус: Розы -15" in e["text"] for e in ev), r
    d.post("/api/stock/receive-batch", {"rows": [{"item_id": rose["id"], "qty": 50}]}, expect=200)
    assert _qty(d, rose["id"]) == 35
    # настройка — своя у каждой студии
    assert new_studio(server).get("/api/stock").json()["allow_negative"] is False
