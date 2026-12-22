"""Профили: получатели заказчика, важные даты и «Скоро праздники», адреса и аналитика клиента."""
import uuid
from datetime import date, timedelta

from app.domain import rules
from tests.test_api import flor, mgr, new_studio, today  # noqa: F401  (фикстуры)


def _order(server, c, phone, **extra):
    u = uuid.uuid4().hex[:6]
    body = {"name": "Алия Профиль", "phone": phone, "items": "Пионы", "addr": f"ул. Абая {u}",
            "due_date": (today(server) + timedelta(days=1)).isoformat(), "due_time": "12:00", "channel": "WhatsApp", "confirm_duplicate": True, **extra}
    r = c.post("/api/orders", body)
    assert r.status_code == 201, r.text
    return r.json()["order"]


def _phone():
    return f"+7707{uuid.uuid4().int % 10_000_000:07d}"


def test_dates_rules():
    t = date(2026, 12, 22)
    assert rules.validate_client_date({"title": "ДР", "date": "2030-01-01"}, 2026)[1] == {"date": "Такой даты нет"}
    assert rules.validate_client_date({"title": "", "date": "13-01"}, 2026)[1].keys() == {"title", "date"}
    assert rules.validate_client_date({"title": "ДР", "date": "12-25", "remind_days": 99}, 2026)[1] == {"remind_days": "За сколько дней напомнить: от 0 до 30"}
    rows = [{"id": "a", "title": "A", "month": 12, "day": 25, "year": 1990, "remind_days": 3, "done_year": None},
            {"id": "b", "title": "B", "month": 1, "day": 2, "year": None, "remind_days": 3, "done_year": None},
            {"id": "c", "title": "C", "month": 12, "day": 23, "year": None, "remind_days": 3, "done_year": 2026},
            {"id": "d", "title": "D", "month": 3, "day": 1, "year": None, "remind_days": 3, "done_year": None}]
    up = rules.upcoming_dates(rows, t, 14)
    # через год — переход через Новый год; отработанная в этом году — скрыта; далёкая — не в списке
    assert [(x["id"], x["days_left"], x["due"]) for x in up] == [("a", 3, True), ("b", 11, False)]
    assert up[0]["age"] == 36 and up[1]["next"] == "2027-01-02"


def test_recipients_linked_from_orders(server):
    d = new_studio(server)
    ph, mom = _phone(), _phone()
    o1 = _order(server, d, ph, recipient_name="Мама", recipient_phone=mom, price=20000, paid=20000)
    o2 = _order(server, d, ph, recipient_name="Гульнара (мама)", recipient_phone=mom, price=30000, paid=10000)
    o3 = _order(server, d, ph, recipient_name="Коллега Ержан", price=10000)
    o4 = _order(server, d, ph, recipient_name="коллега ержан", price=5000)
    _order(server, d, ph)  # сам себе — без получателя
    assert o1["recipient_id"] == o2["recipient_id"] and o3["recipient_id"] == o4["recipient_id"] and o1["recipient_id"] != o3["recipient_id"]
    p = d.get(f"/api/clients/{o1['client_id']}/profile", expect=200).json()
    recs = {r["name"]: r for r in p["recipients"]}
    # по телефону — один человек, имя берётся последнее; по имени без телефона — без учёта регистра
    assert set(recs) == {"Гульнара (мама)", "Коллега Ержан"} and recs["Гульнара (мама)"]["orders_count"] == 2 and recs["Гульнара (мама)"]["total"] == 50000
    st = p["stats"]
    assert st["orders_count"] == 5 and st["total"] == 65000 and st["unpaid"] == 35000 and st["avg_check"] == 13000 and st["top_channel"] == "WhatsApp"
    assert len(p["addresses"]) == 5 and p["addresses"][0]["cnt"] == 1
    # правка получателя в заказе переводит заказ на другого человека
    r = d.call("PATCH", f"/api/orders/{o3['id']}", {"recipient_phone": mom, "recipient_name": "Мама", "base_rev": o3["rev"]}, expect=200).json()["order"]
    assert r["recipient_id"] == o1["recipient_id"]
    rp = d.get(f"/api/recipients/{o1['recipient_id']}", expect=200).json()
    assert rp["recipient"]["orders_count"] == 3 and rp["recipient"]["client_name"] == "Алия Профиль" and len(rp["orders"]) == 3
    assert d.call("PATCH", f"/api/recipients/{o1['recipient_id']}", {"note": "Любит белые пионы"}, expect=200).json()["recipient"]["note"] == "Любит белые пионы"
    assert d.call("PATCH", f"/api/recipients/{o1['recipient_id']}", {"note": "x" * 501}).status_code == 422


def test_dates_and_reminders(server):
    d = new_studio(server)
    t = today(server)
    o = _order(server, d, _phone(), recipient_name="Мама", recipient_phone=_phone())
    cid = o["client_id"]
    soon, later = t + timedelta(days=2), t + timedelta(days=40)
    r = d.post(f"/api/clients/{cid}/dates", {"title": "День рождения мамы", "date": f"1965-{soon:%m-%d}", "recipient_id": o["recipient_id"]}, expect=201).json()
    d.post(f"/api/clients/{cid}/dates", {"title": "Годовщина", "date": f"{later:%m-%d}"}, expect=201)
    assert d.post(f"/api/clients/{cid}/dates", {"title": "Х", "date": "02-30"}).status_code == 422
    assert d.post(f"/api/clients/{cid}/dates", {"title": "Х", "date": "01-01", "recipient_id": str(uuid.uuid4())}).status_code == 422
    assert [x["title"] for x in r["dates"]] == ["День рождения мамы"] and r["dates"][0]["recipient_name"] == "Мама"
    rem = d.get("/api/reminders", expect=200).json()["items"]
    assert [(x["title"], x["days_left"], x["due"], x["client_name"]) for x in rem] == [("День рождения мамы", 2, True, "Алия Профиль")]
    assert rem[0]["last_order_id"] == o["id"] and rem[0]["age"] == soon.year - 1965
    # «Связались» — до следующего года не напоминаем
    d.post(f"/api/reminders/{rem[0]['id']}/done", {}, expect=200)
    assert d.get("/api/reminders").json()["items"] == []
    dates = d.get(f"/api/clients/{cid}/profile").json()["dates"]
    assert len(dates) == 2
    d.call("DELETE", f"/api/clients/{cid}/dates/{dates[1]['id']}", expect=200)
    assert d.call("DELETE", f"/api/clients/{cid}/dates/{dates[1]['id']}").status_code == 404


def test_profiles_access_and_isolation(server, mgr, flor):
    d, other = new_studio(server), new_studio(server)
    o = _order(server, d, _phone(), recipient_name="Мама", recipient_phone=_phone())
    cid, rid = o["client_id"], o["recipient_id"]
    d.post(f"/api/clients/{cid}/dates", {"title": "ДР", "date": "01-01"}, expect=201)
    dates = d.get(f"/api/clients/{cid}/profile").json()["dates"]
    # другая студия не видит профиль, получателя, даты и не может их менять
    assert other.call("GET", f"/api/clients/{cid}/profile").status_code == 404
    assert other.call("GET", f"/api/recipients/{rid}").status_code == 404
    assert other.call("PATCH", f"/api/recipients/{rid}", {"note": "x"}).status_code == 404
    assert other.call("POST", f"/api/clients/{cid}/dates", {"title": "x", "date": "01-01"}).status_code == 404
    assert other.call("DELETE", f"/api/clients/{cid}/dates/{dates[0]['id']}").status_code == 404
    assert other.call("POST", f"/api/reminders/{dates[0]['id']}/done", {}).status_code == 404
    assert all(x["client_id"] != cid for x in other.get("/api/reminders").json()["items"])
    # дата не может ссылаться на получателя другого заказчика
    o2 = _order(server, d, _phone(), recipient_name="Друг", recipient_phone=_phone())
    assert d.post(f"/api/clients/{cid}/dates", {"title": "x", "date": "01-01", "recipient_id": o2["recipient_id"]}).status_code == 422
    # флорист: ни профилей, ни напоминаний; в заказе нет ссылки на получателя
    assert flor.call("GET", "/api/reminders").status_code == 403
    assert flor.call("GET", f"/api/recipients/{rid}").status_code == 403
    demo_order = mgr.get("/api/orders?date=all").json()["orders"][0]
    mgr.post(f"/api/orders/{demo_order['id']}/send", {})
    fo = flor.get(f"/api/orders/{demo_order['id']}")
    assert fo.status_code != 200 or "recipient_id" not in fo.json()["order"]
    # демо-студия: в «Скоро праздники» есть даты из демо-данных
    assert len(mgr.get("/api/reminders").json()["items"]) >= 2
