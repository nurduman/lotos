"""Состав букета из склада (цена и списание), свой список каналов студии, совмещение ролей менеджер + флорист."""
import uuid
from datetime import timedelta

from tests.test_api import Client, flor, mgr, new_studio, today  # noqa: F401  (фикстуры)


def _login(server, email, pw="password123"):
    c = Client(server)
    c.token = c.post("/api/auth/login", {"email": email, "password": pw}, expect=200).json()["token"]
    return c


def _staff(server, boss, role="manager", also_florist=False):
    email = f"{role}-{uuid.uuid4().hex[:8]}@studio.kz"
    u = boss.post("/api/team", {"name": f"Сотрудник {role}", "email": email, "password": "password123", "role": role,
                                "also_florist": also_florist}, expect=201).json()["user"]
    return u, _login(server, email)


def _item(c, name, qty, price, unit="шт"):
    return c.post("/api/stock", {"name": name, "unit": unit, "qty": qty, "min_qty": 0, "price": price}, expect=201).json()["item"]


def _order(server, c, **extra):
    u = uuid.uuid4().hex[:6]
    body = {"name": f"Клиент {u}", "phone": f"+7702{int(u, 16) % 10_000_000:07d}", "addr": f"ул. Абая {u}",
            "due_date": (today(server) + timedelta(days=1)).isoformat(), "due_time": "12:00", "channel": "WhatsApp", **extra}
    return c.post("/api/orders", body)


def test_lines_from_stock_price_and_writeoff(server):
    d = new_studio(server)
    rose, ribbon = _item(d, "Роза Эквадор", 10, 1200), _item(d, "Лента", 3, 300, "рул")
    # состав без текста — можно, если выбраны позиции; повтор позиции складывается
    r = _order(server, d, items="", lines=[{"item_id": rose["id"], "qty": 5}, {"item_id": ribbon["id"], "qty": 1},
                                           {"item_id": rose["id"], "qty": 2}], price=9000)
    assert r.status_code == 201, r.text
    o = r.json()["order"]
    assert [(x["name"], x["qty"], x["price"]) for x in o["lines"]] == [("Роза Эквадор", 7, 1200), ("Лента", 1, 300)]
    assert o["lines_total"] == 7 * 1200 + 300 and o["price"] == 9000  # сумму менеджер может поправить вручную
    # ни состава, ни позиций — ошибка; чужая или несуществующая позиция — ошибка
    assert _order(server, d, items="", lines=[]).json()["error"]["fields"].keys() >= {"items"}
    bad = _order(server, d, items="x", lines=[{"item_id": str(uuid.uuid4()), "qty": 1}])
    assert bad.status_code == 422 and "lines" in bad.json()["error"]["fields"]
    other = new_studio(server)
    foreign = _item(other, "Чужая роза", 5, 100)
    assert _order(server, d, items="x", lines=[{"item_id": foreign["id"], "qty": 1}]).status_code == 422
    assert _order(server, d, items="x", lines=[{"item_id": rose["id"], "qty": 0}]).status_code == 422
    # флорист видит состав без цен
    _, fl = _staff(server, d, "florist")
    d.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}").json()["order"]
    assert fo["lines"] == [{"name": "Роза Эквадор", "unit": "шт", "qty": 7}, {"name": "Лента", "unit": "рул", "qty": 1}]
    assert "price" not in fo and "lines_total" not in fo
    # «Букет собран» списывает со склада один раз; чего не хватило — пишется в журнал
    d.patch(f"/api/orders/{o['id']}", {"lines": [{"item_id": rose["id"], "qty": 12}, {"item_id": ribbon["id"], "qty": 1}], "notify": True}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}").json()["order"]
    fl.post(f"/api/orders/{o['id']}/ack", {"rev": fo["sent_rev"]}, expect=200)
    fl.post(f"/api/orders/{o['id']}/complete", {"rev": fo["sent_rev"], "checklist": fl.checks(o['id'])}, expect=200)
    stock = {x["name"]: x["qty"] for x in d.get("/api/stock").json()["items"]}
    assert stock == {"Роза Эквадор": 0, "Лента": 2}
    ev = d.get(f"/api/orders/{o['id']}").json()["events"]
    done = [e for e in ev if e["kind"] == "complete"][-1]["text"]
    assert "Списано со склада" in done and "Роза Эквадор — не хватило 2 шт" in done
    # вернули в сборку и собрали снова — второй раз не списывается
    d.patch(f"/api/orders/{o['id']}", {"comment": "Поправить ленту", "notify": True}, expect=200)
    fo = fl.get(f"/api/orders/{o['id']}").json()["order"]
    assert fo["status"] == "assembling"
    fl.post(f"/api/orders/{o['id']}/ack", {"rev": fo["sent_rev"]}, expect=200)
    fl.post(f"/api/orders/{o['id']}/complete", {"rev": fo["sent_rev"], "checklist": fl.checks(o['id'])}, expect=200)
    assert {x["name"]: x["qty"] for x in d.get("/api/stock").json()["items"]} == stock
    # журнал изменений показывает состав словами, поиск находит по позиции
    edit = [e for e in ev if e["kind"] == "edit"][-1]["changes"][0]
    assert edit["field"] == "lines" and edit["now"] == "Роза Эквадор × 12 шт, Лента × 1 рул"
    assert any(x["id"] == o["id"] for x in d.get("/api/orders?date=all&q=эквадор").json()["orders"])


def test_stock_price_edit_and_validation(server):
    d = new_studio(server)
    it = _item(d, "Пион", 4, 0)
    assert d.patch(f"/api/stock/{it['id']}", {"price": -1}).status_code == 422
    assert d.patch(f"/api/stock/{it['id']}", {"price": 2500}, expect=200).json()["item"]["price"] == 2500
    _, fl = _staff(server, d, "florist")
    assert fl.patch(f"/api/stock/{it['id']}", {"price": 1}).status_code == 403
    assert new_studio(server).patch(f"/api/stock/{it['id']}", {"price": 1}).status_code == 404


def test_studio_channels(server, mgr):
    d = new_studio(server)
    assert d.get("/api/me").json()["tenant"]["channels"][0] == "Instagram"
    assert d.call("PUT", "/api/settings/channels", {"channels": []}).status_code == 422
    assert d.call("PUT", "/api/settings/channels", {"channels": ["x" * 31]}).status_code == 422
    r = d.call("PUT", "/api/settings/channels", {"channels": [" Wolt ", "wolt", "Instagram", "", "2GIS"]}, expect=200).json()
    assert r["channels"] == ["Wolt", "Instagram", "2GIS"]
    assert d.get("/api/me").json()["tenant"]["channels"] == ["Wolt", "Instagram", "2GIS"]
    assert _order(server, d, items="Розы", channel="Wolt").status_code == 201
    assert _order(server, d, items="Розы", channel="Telegram").status_code == 422  # убран из списка студии
    assert d.get("/api/orders?date=all&channel=Wolt").status_code == 200
    # у другой студии список свой
    assert new_studio(server).get("/api/me").json()["tenant"]["channels"][0] == "Instagram"
    # менеджер список не меняет; в демо — никто
    _, m = _staff(server, d, "manager")
    assert m.call("PUT", "/api/settings/channels", {"channels": ["A"]}).status_code == 403
    assert mgr.call("PUT", "/api/settings/channels", {"channels": ["A"]}).status_code == 403


def test_manager_can_also_be_florist(server):
    d = new_studio(server)
    mu, m = _staff(server, d, "manager", also_florist=True)
    me = m.get("/api/me").json()["user"]
    assert me["role"] == "manager" and me["roles"] == ["manager", "florist"]
    login = Client(server).post("/api/auth/login", {"email": mu["email"], "password": "password123"}, expect=200).json()
    assert login["user"]["roles"] == ["manager", "florist"]
    o = _order(server, m, items="Розы 5 шт").json()["order"]
    m.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    full = m.get(f"/api/orders/{o['id']}").json()["order"]
    assert "phone" in full  # как менеджер видит всё
    m.post(f"/api/orders/{o['id']}/ack", {"rev": full["sent_rev"]}, expect=200)
    r = m.post(f"/api/orders/{o['id']}/complete", {"rev": full["sent_rev"], "checklist": m.checks(o['id'])}, expect=200).json()["order"]
    assert r["status"] == "ready" and "phone" in r
    # очередь «К сборке» для совмещающего — только переданные флористу заказы
    unsent = _order(server, m, items="Не отправлен").json()["order"]
    queue = m.get("/api/orders?date=all&queue=1").json()["orders"]
    assert o["id"] in [x["id"] for x in queue] and unsent["id"] not in [x["id"] for x in queue]
    # просто менеджер собирать не может, флорист — не менеджер
    _, plain = _staff(server, d, "manager")
    o2 = _order(server, d, items="Тюльпаны").json()["order"]
    d.post(f"/api/orders/{o2['id']}/send", {}, expect=200)
    assert plain.post(f"/api/orders/{o2['id']}/ack", {"rev": 1}).status_code == 403
    fu, fl = _staff(server, d, "florist", also_florist=True)
    assert fu["also_florist"] is False and fl.get("/api/team").status_code == 403
    # снять совмещение — доступ к сборке пропадает сразу, без перевхода
    d.post(f"/api/team/{mu['id']}/roles", {"also_florist": False}, expect=200)
    assert m.post(f"/api/orders/{o2['id']}/ack", {"rev": 1}).status_code == 403
    assert m.get("/api/me").json()["user"]["roles"] == ["manager"]


def test_role_changes_are_guarded(server, mgr):
    d = new_studio(server)
    mu, m = _staff(server, d, "manager")
    fu, _ = _staff(server, d, "florist")
    me = d.get("/api/me").json()["user"]
    assert m.post(f"/api/team/{fu['id']}/roles", {"role": "director"}).status_code == 403  # повысить до директора — только директор
    assert m.post(f"/api/team/{me['id']}/roles", {"also_florist": True}).status_code == 403  # менять директора — только директор
    assert m.post(f"/api/team/{mu['id']}/roles", {"role": "florist"}).status_code == 409  # себе роль не меняют
    assert m.post(f"/api/team/{fu['id']}/roles", {"role": "boss"}).status_code == 422
    r = m.post(f"/api/team/{fu['id']}/roles", {"role": "manager", "also_florist": True}, expect=200).json()["user"]
    assert r["role"] == "manager" and r["also_florist"] is True
    assert new_studio(server).post(f"/api/team/{fu['id']}/roles", {"also_florist": False}).status_code == 404
    # демо-студия общая: роли там не меняются
    demo_team = mgr.get("/api/team").json()["users"]
    assert mgr.post(f"/api/team/{demo_team[-1]['id']}/roles", {"also_florist": True}).status_code == 403
