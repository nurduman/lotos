"""Этап 4 (PRD-3, без себестоимости): справочник услуг, услуги в заказе входят в расчётную цену,
цена фиксируется при сохранении, флорист видит только названия, прибыль и налоги не меняются."""
from app.domain import finance as fin, rules
from tests.test_api import new_studio
from tests.test_order_stock_roles import _item, _order, _staff


def test_calc_price_with_services_unit():
    lines = [{"price": 1000, "qty": 25, "kind": "flower"}]
    svc = [{"name": "Оформление", "qty": 2, "price": 1500}]
    assert rules.svc_total(svc) == 3000
    assert rules.calc_price(lines, 1500, svc) == 25000 + 1500 + 3000 == 29500
    assert rules.calc_price(lines, 1500) == 26500  # без услуг — как раньше
    assert rules.parse_svc([{"service_id": "x", "qty": 1}])[1]
    sid = "6f1c1f8e-1111-4a2b-9c3d-123456789abc"
    assert rules.parse_svc([{"service_id": sid, "qty": 1}, {"service_id": sid.upper(), "qty": 2}]) == ([{"service_id": sid, "qty": 3}], None)
    assert rules.parse_svc([{"service_id": sid, "qty": 100}])[1] and rules.parse_svc([{"service_id": sid, "qty": 0}])[1]
    assert rules.parse_svc([{"service_id": sid, "qty": 1}] * 21)[1]
    assert "Услуги выполнены: Оформление × 2" in rules.florist_checks({"svc": svc})
    # формула прибыли не зависит от услуг: те же доходы и расходы — тот же результат
    assert fin.pnl(100000, [])["profit"] == 100000


def test_services_directory_roles_and_isolation(server):
    d = new_studio(server)
    s = d.post("/api/services", {"name": " Оформление ", "price": "1 500"}, expect=201).json()["service"]
    assert (s["name"], s["price"], s["active"]) == ("Оформление", 1500, True)
    assert d.post("/api/services", {"name": "оформление", "price": 1}).status_code == 409
    assert d.post("/api/services", {"name": "", "price": 1}).status_code == 422
    assert d.post("/api/services", {"name": "x" * 61, "price": 1}).status_code == 422
    assert d.post("/api/services", {"name": "Минус", "price": -1}).status_code == 422
    _, mg = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    assert mg.get("/api/services", expect=200).json()["services"][0]["price"] == 1500
    assert mg.post("/api/services", {"name": "Коробка", "price": 100}).status_code == 403
    assert mg.patch(f"/api/services/{s['id']}", {"price": 1}).status_code == 403
    assert fl.get("/api/services").status_code == 403
    other = new_studio(server)
    assert other.get("/api/services").json()["services"] == []
    assert other.patch(f"/api/services/{s['id']}", {"price": 1}).status_code == 404
    d.patch(f"/api/services/{s['id']}", {"active": False}, expect=200)
    assert d.get("/api/services?active=1").json()["services"] == []


def test_services_in_order_price_fixed_and_florist_view(server):
    d = new_studio(server)
    rose = _item(d, "Розы", 100, 1000)
    sv = d.post("/api/services", {"name": "Оформление", "price": 1500}, expect=201).json()["service"]
    box = d.post("/api/services", {"name": "Коробка", "price": 3000}, expect=201).json()["service"]
    r = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 25}], pack_price=1500,
               svc=[{"service_id": sv["id"], "qty": 2}], price=29500)
    assert r.status_code == 201, r.text
    o = r.json()["order"]
    assert o["svc"] == [{"service_id": sv["id"], "name": "Оформление", "qty": 2, "price": 1500}]
    assert (o["svc_total"], o["calc_price"], o["price_vs_lines"]["diff"]) == (3000, 29500, 0)
    # чужая или выключенная услуга — ошибка
    other = new_studio(server)
    foreign = other.post("/api/services", {"name": "Чужая", "price": 1}, expect=201).json()["service"]
    assert _order(server, d, items="x", svc=[{"service_id": foreign["id"], "qty": 1}]).status_code == 422
    # справочник подорожал — в сохранённом заказе цена прежняя, даже после правки количества
    d.patch(f"/api/services/{sv['id']}", {"price": 2000}, expect=200)
    p = d.patch(f"/api/orders/{o['id']}", {"svc": [{"service_id": sv["id"], "qty": 3}, {"service_id": box["id"], "qty": 1}]}, expect=200).json()["order"]
    assert [(x["name"], x["qty"], x["price"]) for x in p["svc"]] == [("Оформление", 3, 1500), ("Коробка", 1, 3000)]
    assert p["calc_price"] == 25000 + 1500 + 4500 + 3000
    ev = d.get(f"/api/orders/{o['id']}").json()["events"]
    ch = [c for e in ev for c in (e.get("changes") or []) if c["field"] == "svc"]
    assert ch and ch[0]["was"] == "Оформление × 2" and ch[0]["now"] == "Оформление × 3, Коробка × 1", ch
    d.patch(f"/api/services/{box['id']}", {"active": False}, expect=200)  # выключенная услуга остаётся в заказе
    d.patch(f"/api/orders/{o['id']}", {"svc": [{"service_id": box["id"], "qty": 2}]}, expect=200)
    assert d.patch(f"/api/orders/{o['id']}", {"svc": [{"service_id": "6f1c1f8e-1111-4a2b-9c3d-123456789abc", "qty": 1}]}).status_code == 422
    # флорист видит, какие услуги нужны, но без цен; услуга — пункт проверки перед «Собран»
    _, fl = _staff(server, d, "florist")
    d.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}").json()["order"]
    assert fo["svc"] == [{"name": "Коробка", "qty": 2}] and "svc_total" not in fo and "calc_price" not in fo
    assert "Услуги выполнены: Коробка × 2" in fo["checks"]


def test_services_do_not_change_finance(server):
    d = new_studio(server)
    sv = d.post("/api/services", {"name": "Оформление", "price": 1500}, expect=201).json()["service"]
    before = d.get("/api/fin/entries").json()["entries"]
    o = _order(server, d, items="Букет", svc=[{"service_id": sv["id"], "qty": 1}], price=10000).json()["order"]
    d.patch(f"/api/services/{sv['id']}", {"price": 5000}, expect=200)
    assert d.get("/api/fin/entries").json()["entries"] == before  # ни справочник, ни услуга в заказе не создают операций
    assert d.get(f"/api/orders/{o['id']}").json()["order"]["price"] == 10000
