"""RM-01 и RM-02: потерянные правки заказа, повторная отправка формы, параллельные дубли."""
import concurrent.futures as cf
import uuid
from datetime import timedelta

from tests.test_api import Client, mgr, today  # noqa: F401  (фикстура mgr)


def new_order(server, mgr, days=20, **extra):
    d = (today(server) + timedelta(days=days)).isoformat()
    u = uuid.uuid4().hex[:6]
    body = {"name": f"Клиент {u}", "phone": f"+7701{int(u, 16) % 10_000_000:07d}", "addr": f"ул. Тестовая {u}",
            "due_date": d, "due_time": "12:00", "items": "Розы 5 шт.", "price": 25000, "channel": "WhatsApp", **extra}
    return mgr.post("/api/orders", body, expect=201).json()["order"]


def test_stale_edit_same_field_is_rejected(server, mgr):
    o = new_order(server, mgr)
    base = o["rev"]
    # менеджер B меняет сумму
    mgr.patch(f"/api/orders/{o['id']}", {"price": 30000, "base_rev": base}, expect=200)
    # менеджер A со старым экраном тоже меняет сумму — его правка не должна молча затереть правку B
    e = mgr.patch(f"/api/orders/{o['id']}", {"price": 10000, "base_rev": base}, expect=409).json()["error"]
    assert e["code"] == "stale" and set(e["fields"]) == {"price"}
    assert e["order"]["price"] == 30000 and e["theirs"][0]["now"] == "30000"
    assert mgr.get(f"/api/orders/{o['id']}").json()["order"]["price"] == 30000
    # после обновления экрана (новая base_rev) сохранить можно
    r = mgr.patch(f"/api/orders/{o['id']}", {"price": 10000, "base_rev": e["order"]["rev"]}, expect=200).json()
    assert r["changed"] and r["order"]["price"] == 10000


def test_stale_edit_other_fields_are_merged(server, mgr):
    o = new_order(server, mgr)
    base = o["rev"]
    mgr.patch(f"/api/orders/{o['id']}", {"price": 31000, "base_rev": base}, expect=200)
    r = mgr.patch(f"/api/orders/{o['id']}", {"comment": "Позвонить за час", "base_rev": base}, expect=200).json()["order"]
    assert r["price"] == 31000 and r["comment"] == "Позвонить за час"


def test_stale_same_value_is_not_conflict(server, mgr):
    o = new_order(server, mgr)
    base = o["rev"]
    mgr.patch(f"/api/orders/{o['id']}", {"due_time": "15:00", "base_rev": base}, expect=200)
    r = mgr.patch(f"/api/orders/{o['id']}", {"due_time": "15:00", "base_rev": base}, expect=200).json()
    assert r["changed"] is False


def test_base_rev_validation_and_legacy_clients(server, mgr):
    o = new_order(server, mgr)
    assert mgr.patch(f"/api/orders/{o['id']}", {"price": 1, "base_rev": "abc"}).status_code == 422
    # без base_rev — прежнее поведение (последняя запись побеждает)
    mgr.patch(f"/api/orders/{o['id']}", {"price": 32000}, expect=200)
    assert mgr.patch(f"/api/orders/{o['id']}", {"price": 33000}, expect=200).json()["order"]["price"] == 33000


def test_parallel_stale_edits_only_one_wins(server, mgr):
    o = new_order(server, mgr)
    base = o["rev"]

    def edit(i):
        return mgr.patch(f"/api/orders/{o['id']}", {"price": 40000 + i, "base_rev": base}).status_code
    with cf.ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(edit, range(6)))
    assert sorted(codes) == [200] + [409] * 5


# ---------------- RM-02: повторы и гонки ----------------
def test_repeat_form_returns_same_order(server, mgr):
    fid = uuid.uuid4().hex
    a = new_order(server, mgr, days=21, form_id=fid)
    d = (today(server) + timedelta(days=21)).isoformat()
    r = mgr.post("/api/orders", {"name": a["name"], "phone": a["phone"], "addr": a["addr"], "due_date": d, "due_time": "12:00",
                                 "items": "Розы 5 шт.", "form_id": fid}, expect=200).json()
    assert r["repeat"] is True and r["order"]["id"] == a["id"]


def test_parallel_repeat_form_creates_one_order(server, mgr):
    fid = uuid.uuid4().hex
    d = (today(server) + timedelta(days=22)).isoformat()
    body = {"name": "Двойной клик", "phone": "+77017770001", "addr": f"ул. Повторная {fid[:6]}", "due_date": d, "due_time": "10:00",
            "items": "Тюльпаны 9 шт.", "form_id": fid}
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: mgr.post("/api/orders", body), range(6)))
    assert sorted(r.status_code for r in res) == [200] * 5 + [201]
    assert len({r.json()["order"]["id"] for r in res}) == 1


def test_parallel_duplicates_are_detected(server, mgr):
    """Раньше 8 одинаковых параллельных заказов создавались все (проверка дублей шла без блокировки)."""
    u = uuid.uuid4().hex[:6]
    d = (today(server) + timedelta(days=23)).isoformat()
    body = {"name": "Гонка", "phone": "+77017770002", "addr": f"ул. Гоночная {u}", "due_date": d, "due_time": "11:00", "items": "Пионы 5 шт."}
    with cf.ThreadPoolExecutor(8) as ex:
        codes = sorted(ex.map(lambda i: mgr.post("/api/orders", {**body, "form_id": uuid.uuid4().hex}).status_code, range(8)))
    assert codes == [201] + [409] * 7


def test_invalid_form_id_is_ignored(server, mgr):
    a = new_order(server, mgr, days=24, form_id="x")
    assert a["id"]
