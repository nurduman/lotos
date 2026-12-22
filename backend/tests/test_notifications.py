"""Уведомления: лента чужих действий, непрочитанное по пользователю, фильтры, изоляция студий и ролей, «Что нового»."""
from app.domain.releases import LATEST, RELEASES
from tests.test_api import new_studio
from tests.test_bulk_kind import _item, _order
from tests.test_order_stock_roles import _staff


def test_feed_shows_others_actions_not_mine(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    _, fl = _staff(server, boss, "florist")
    rose = _item(boss, "Розы", 50, 900)
    o = _order(server, mg, [{"item_id": rose, "qty": 5}], price=4500)
    rev = mg.post(f"/api/orders/{o['id']}/send", {}, expect=200).json()["order"]["rev"]
    fl.post(f"/api/orders/{o['id']}/ack", {"rev": rev}, expect=200)
    fl.post(f"/api/orders/{o['id']}/question", {"text": "Нет красной ленты, можно белую?"}, expect=200)
    boss.post("/api/stock/receive-batch", {"rows": [{"item_id": rose, "qty": 20}], "reason": "Накладная 5"}, expect=200)

    r = mg.get("/api/notifications", expect=200).json()
    kinds = [(x["src"], x["kind"]) for x in r["items"]]
    assert ("order", "created") not in kinds and ("order", "send") not in kinds  # свои действия не показываем
    assert ("order", "ack") in kinds and ("order", "question") in kinds
    stock = next(x for x in r["items"] if x["src"] == "stock")
    assert stock["text"] == "Накладная 5" and stock["items"] == [{"item": "Розы", "unit": "шт", "delta": 20}]
    q = next(x for x in r["items"] if x["kind"] == "question")
    assert q["number"] == o["number"] and q["actor"] == "Сотрудник florist" and q["cat"] == "florist" and q["unread"]
    assert r["unread"] == len(r["items"]) == 3
    # списание по заказу не дублирует события заказа: в ленте нет «stock» без накладной
    assert all(x["text"] for x in r["items"] if x["src"] == "stock")

    # директор видит и действия менеджера
    kinds_boss = {x["kind"] for x in boss.get("/api/notifications").json()["items"]}
    assert {"created", "send", "ack", "question"} <= kinds_boss and "receive" not in kinds_boss  # свой приход не показан

    # фильтры
    assert {x["cat"] for x in mg.get("/api/notifications", cat="florist").json()["items"]} == {"florist"}
    assert [x["src"] for x in mg.get("/api/notifications", cat="stock").json()["items"]] == ["stock"]
    assert mg.get("/api/notifications", cat="x").status_code == 422


def test_seen_marks_read_and_new_event_counts_again(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    rose = _item(boss, "Пионы", 10, 2500)
    boss.post(f"/api/stock/{rose}/receive", {"qty": 5, "reason": "Привезли"}, expect=200)
    r = mg.get("/api/notifications").json()
    assert r["unread"] == 1
    last = r["items"][0]["at"]
    assert mg.post("/api/notifications/seen", {"at": last}, expect=200).json()["unread"] == 0
    assert mg.get("/api/notifications/count").json()["unread"] == 0
    assert not mg.get("/api/notifications").json()["items"][0]["unread"]
    # время из будущего не «прочитывает» то, что ещё не случилось
    mg.post("/api/notifications/seen", {"at": "2099-01-01T00:00:00+00:00"}, expect=200)
    boss.post(f"/api/stock/{rose}/receive", {"qty": 2, "reason": "Довезли"}, expect=200)
    assert mg.get("/api/notifications/count").json()["unread"] == 1
    # отметка назад не возвращает непрочитанное
    mg.post("/api/notifications/seen", {"at": "2000-01-01T00:00:00+00:00"}, expect=200)
    assert mg.get("/api/notifications/count").json()["unread"] == 1
    assert mg.post("/api/notifications/seen", {"at": "вчера"}).status_code == 422
    # прочтение у одного сотрудника не влияет на другого
    _, mg2 = _staff(server, boss, "manager")
    assert mg2.get("/api/notifications/count").json()["unread"] == 2


def test_isolation_and_roles(server):
    a, b = new_studio(server), new_studio(server)
    _, fl = _staff(server, a, "florist")
    rose = _item(a, "Розы белые", 10, 1000)
    a.post(f"/api/stock/{rose}/receive", {"qty": 3, "reason": "Секретная накладная"}, expect=200)
    _order(server, a, [{"item_id": rose, "qty": 1}], price=1000)
    # другая студия не видит ни заказов, ни склада студии A
    rb = b.get("/api/notifications", expect=200).json()
    assert rb["items"] == [] and rb["unread"] == 0
    # флорист не открывает ленту менеджера (там телефоны, цены, клиенты)
    for path in ("/api/notifications", "/api/notifications/count", "/api/whatsnew"):
        assert fl.get(path).status_code == 403
    assert fl.post("/api/notifications/seen", {"at": "2026-01-01T00:00:00Z"}).status_code == 403
    assert b.get("/api/notifications").status_code == 200
    from tests.test_api import Client
    assert Client(server).get("/api/notifications").status_code == 401


def test_whatsnew(server):
    boss = new_studio(server)
    assert boss.get("/api/notifications/count").json()["whatsnew"] is True
    r = boss.get("/api/whatsnew", expect=200).json()
    assert r["latest"] == LATEST == RELEASES[0]["v"] and r["releases"][0]["items"]
    assert [x["v"] for x in RELEASES] == sorted((x["v"] for x in RELEASES), reverse=True)  # новые сверху
    boss.post("/api/whatsnew/seen", {}, expect=200)
    assert boss.get("/api/notifications/count").json()["whatsnew"] is False
