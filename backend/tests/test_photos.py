"""Фото букета: загрузка флористом и менеджером, только JPEG и в пределах размера, просмотр по ролям и студиям, удаление."""
import requests

from tests.test_api import Client, new_studio
from tests.test_bulk_kind import _item, _order
from tests.test_order_stock_roles import _staff

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + bytes(range(256)) * 20 + b"\xff\xd9"


def up(c: Client, oid, data=JPEG, ctype="image/jpeg"):
    h = {"Authorization": f"Bearer {c.token}", "Content-Type": ctype}
    return requests.post(f"{c.base}/api/orders/{oid}/photos", data=data, headers=h, timeout=10)


def raw(c: Client, pid):
    return requests.get(f"{c.base}/api/photos/{pid}", headers={"Authorization": f"Bearer {c.token}"}, timeout=10)


def test_photo_flow_and_roles(server):
    boss = new_studio(server)
    _, mg = _staff(server, boss, "manager")
    _, fl = _staff(server, boss, "florist")
    rose = _item(boss, "Розы фото", 20, 900)
    o = _order(server, mg, [{"item_id": rose, "qty": 3}], price=2700)

    # флорист не видит заказ, пока его не передали на сборку
    assert up(fl, o["id"]).status_code == 404
    mg.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    r = up(fl, o["id"])
    assert r.status_code == 201, r.text
    pid = r.json()["photos"][0]["id"]
    assert r.json()["photos"][0]["author_name"] == "Сотрудник florist"

    # менеджер видит и получает файл как есть
    lst = mg.get(f"/api/orders/{o['id']}/photos", expect=200).json()
    assert lst["enabled"] and [p["id"] for p in lst["photos"]] == [pid]
    g = raw(mg, pid)
    assert g.status_code == 200 and g.content == JPEG and g.headers["content-type"] == "image/jpeg"
    assert "private" in g.headers["cache-control"] and g.headers["x-content-type-options"] == "nosniff"

    # проверки файла
    assert up(mg, o["id"], b"GIF89a" + b"x" * 2000, "image/jpeg").status_code == 422
    assert up(mg, o["id"], JPEG, "image/png").status_code == 422
    assert up(mg, o["id"], b"\xff\xd8\xff" + b"x" * 900_000).status_code == 413
    assert up(mg, o["id"], JPEG[:500]).status_code == 422

    # не больше 6 на заказ
    for _ in range(5):
        assert up(mg, o["id"]).status_code == 201
    r = up(mg, o["id"])
    assert r.status_code == 422 and "до 6" in r.json()["error"]["message"]

    # удалить: автор или менеджер; флорист чужое — нет
    mine = [p for p in mg.get(f"/api/orders/{o['id']}/photos").json()["photos"] if p["author_name"] != "Сотрудник florist"][0]["id"]
    assert fl.call("DELETE", f"/api/photos/{mine}").status_code == 403
    assert len(fl.call("DELETE", f"/api/photos/{pid}", expect=200).json()["photos"]) == 5
    assert raw(mg, pid).status_code == 404
    assert len(mg.call("DELETE", f"/api/photos/{mine}", expect=200).json()["photos"]) == 4

    # другая студия и без входа
    other = new_studio(server)
    some = mg.get(f"/api/orders/{o['id']}/photos").json()["photos"][0]["id"]
    assert raw(other, some).status_code == 404
    assert other.get(f"/api/orders/{o['id']}/photos").status_code == 404
    assert other.call("DELETE", f"/api/photos/{some}").status_code == 404
    assert up(other, o["id"]).status_code == 404
    assert requests.get(f"{server}/api/photos/{some}", timeout=5).status_code == 401

    # обычные запросы по-прежнему ограничены 20 КБ
    assert mg.post("/api/orders/parse", {"text": "x" * 30000}).status_code == 413
    assert mg.get("/api/config").json()["photos"] is True
