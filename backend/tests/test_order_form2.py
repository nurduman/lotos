"""Форма заказа (отзыв 26.12, этап 2): время цифрами, упаковка уровнем с ценой, расчётная цена и запись своей цены
в историю, другие названия позиций склада."""
from datetime import date

from app.domain import rules
from tests.test_api import new_studio
from tests.test_bulk_kind import _order
from tests.test_order_stock_roles import _item, _staff


def test_parse_time_digits():
    for raw, want in [("18", "18:00"), ("9", "09:00"), ("1830", "18:30"), ("930", "09:30"), ("18.30", "18:30"), ("18:30", "18:30"), (" 07:05 ", "07:05")]:
        assert rules.parse_time(raw) == want, raw
    for raw in ["24", "2400", "1860", "18:3", "abc", "", "12345", "-1"]:
        assert rules.parse_time(raw) is None, raw
    clean, err = rules.validate_order({"name": "А", "phone": "+77001112233", "addr": "Абая 1", "due_date": date.today().isoformat(), "due_time": "1830",
                                       "items": "Розы"}, date.today())
    assert not err and clean["due_time"] == "18:30"


def test_price_note():
    assert rules.price_note(31500, 31500) == ""
    assert rules.price_note(25000, 0) == ""
    assert rules.price_note(28350, 31500) == "Цена 28\u00a0350 ₸ вместо расчётной 31\u00a0500 ₸ (скидка −10 %)"
    assert "наценка +11,1 %" in rules.price_note(6000, 5400)
    assert rules.calc_price([{"price": 2500, "qty": 12, "kind": "flower"}, {"price": 300, "qty": 1, "kind": "material"}], 1500) == 31500
    assert len(rules.florist_checks({"pack": "", "pack_price": 1500})) == 3


def test_pack_price_calc_and_history(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    peony = _item(boss, "Пионы форма", 50, 2500)["id"]
    # цена = расчётной: в истории без пометки
    o = _order(server, mg, [{"item_id": peony, "qty": 10}], price=26500, pack_price=1500, pack="Упаковка 1 500 ₸", due_time="18")
    assert o["due_time"] == "18:00" and o["pack_price"] == 1500 and o["calc_price"] == 26500
    assert o["price_vs_lines"]["diff"] == 0
    ev = [e["text"] for e in mg.get(f"/api/orders/{o['id']}").json()["events"]]
    assert ev[-1] == "Заказ создан (Телефон)" or not any("вместо расчётной" in t for t in ev)
    # своя цена со скидкой (и бонусов нет) — видно в истории
    o2 = _order(server, mg, [{"item_id": peony, "qty": 10}], price=23850, pack_price=1500, due_time="1930")
    ev = " ".join(e["text"] for e in mg.get(f"/api/orders/{o2['id']}").json()["events"])
    assert "Цена 23\u00a0850 ₸ вместо расчётной 26\u00a0500 ₸ (скидка −10 %)" in ev
    # правка уровня упаковки — изменение в истории
    mg.patch(f"/api/orders/{o2['id']}", {"pack_price": 2000, "pack": "Упаковка 2 000 ₸", "rev": o2["rev"]}, expect=200)
    od = mg.get(f"/api/orders/{o2['id']}").json()
    assert od["order"]["pack_price"] == 2000 and od["order"]["calc_price"] == 27000
    # проверка поля
    r = mg.post("/api/orders", {"name": "А", "phone": "+77001112299", "addr": "Абая 2", "due_date": date.today().isoformat(), "due_time": "12",
                                "items": "Розы", "price": 1000, "pack_price": -5})
    assert r.status_code == 422 and "pack_price" in r.json()["error"]["fields"]
    # флорист не видит цену упаковки (деньги), но видит, что упаковка есть
    _, fl = _staff(server, boss, "florist")
    mg.post(f"/api/orders/{o2['id']}/send", {}, expect=200)
    fo = fl.get(f"/api/orders/{o2['id']}").json()["order"]
    assert "pack_price" not in fo and "calc_price" not in fo and fo["pack"] == "Упаковка 2 000 ₸"
    assert "Упаковка и материалы как в заказе" in fo["checks"]


def test_stock_aliases(server):
    boss = new_studio(server)
    it = boss.post("/api/stock", {"name": "Гвоздики тест", "qty": 5, "price": 450, "aliases": " диантус ;carnation,, "}, expect=201).json()["item"]
    assert it["aliases"] == "диантус, carnation"
    it = boss.patch(f"/api/stock/{it['id']}", {"aliases": "dianthus"}, expect=200).json()["item"]
    assert it["aliases"] == "dianthus" and it["price"] == 450
    it = boss.patch(f"/api/stock/{it['id']}", {"price": 500}, expect=200).json()["item"]
    assert it["aliases"] == "dianthus"  # не передали — не меняется
    assert boss.patch(f"/api/stock/{it['id']}", {"aliases": "x" * 201}).status_code == 422
    # флорист правит склад только через приход/списание
    _, fl = _staff(server, boss, "florist")
    assert fl.patch(f"/api/stock/{it['id']}", {"aliases": "y"}).status_code == 403
    # другая студия не видит и не меняет
    other = new_studio(server)
    assert other.patch(f"/api/stock/{it['id']}", {"aliases": "z"}).status_code == 404
