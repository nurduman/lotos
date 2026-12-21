"""Финансовый модуль: чистая логика и API роли «директор»."""
from datetime import date, timedelta

import uuid

import pytest
import requests

from app.domain import finance as fin
from tests.test_api import Client, new_studio


# ---------------- чистая логика ----------------
def test_payroll_calc_and_caps():
    st = fin.merge_settings({})
    r = fin.calc_payroll(200000, 20000, 5000, 0, st)
    assert r["gross"] == 225000
    assert r["opv"] == 22500 and r["vosms"] == 4500
    assert r["ipn"] == round((225000 - 22500 - 4500 - 30 * 4325) * 0.10)
    assert r["net"] == r["gross"] - r["opv"] - r["vosms"] - r["ipn"]
    assert r["opvr"] == round(225000 * 0.035) and r["oosms"] == 6750 and r["so"] == round((225000 - 22500) * 0.05)
    assert r["cost"] == r["gross"] + r["employer"]
    # маленькая зарплата: ИПН не уходит в минус, штраф не делает начисление отрицательным
    low = fin.calc_payroll(50000, 0, 0, 0, st)
    assert low["ipn"] == 0 and low["net"] == 50000 - low["opv"] - low["vosms"]
    assert fin.calc_payroll(10000, 0, 0, 99999, st)["gross"] == 0
    # потолки баз взносов
    big = fin.calc_payroll(100_000_000, 0, 0, 0, st)
    assert big["opv"] == round(50 * 85000 * 0.10) and big["vosms"] == round(20 * 85000 * 0.02) and big["so"] == round(7 * 85000 * 0.05)


def test_periods_and_parsing():
    assert fin.period_bounds("half", date(2026, 12, 16)) == (date(2026, 7, 1), date(2026, 12, 31))
    assert fin.period_bounds("quarter", date(2026, 5, 2)) == (date(2026, 4, 1), date(2026, 6, 30))
    assert fin.period_bounds("month", date(2028, 2, 10)) == (date(2028, 2, 1), date(2028, 2, 29))
    assert fin.add_months(date(2026, 12, 1), 1) == date(2027, 1, 1) and fin.add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert fin.parse_month("2026-02", date.today()) == date(2026, 2, 1) and fin.parse_month("2026-13", date.today()) is None
    assert fin.parse_amount("12 500 ₸") == 12500 and fin.parse_amount("0") is None and fin.parse_amount("-5") is None and fin.parse_amount("abc") is None
    assert fin.parse_amount("0", allow_zero=True) == 0
    assert fin.period_label("half", date(2026, 7, 1)) == "2 полугодие 2026"
    assert "15.08.2026" in fin.tax_deadlines("half", date(2026, 1, 1), "simplified")[0]
    assert "15.02.2027" in fin.tax_deadlines("half", date(2026, 7, 1), "simplified")[0]


def test_pnl_excludes_owner_moves():
    p = fin.pnl(1_000_000, [
        {"kind": "expense", "category": "Закуп цветов", "amount": 300000},
        {"kind": "expense", "category": "Зарплата", "amount": 200000},
        {"kind": "expense", "category": "Аренда", "amount": 100000},
        {"kind": "expense", "category": "Изъятие владельцем", "amount": 500000},
        {"kind": "income", "category": "Вложения владельца", "amount": 900000},
        {"kind": "income", "category": "Прочий доход", "amount": 50000},
    ])
    assert p["income"] == 1_050_000 and p["expenses"] == 600000 and p["profit"] == 450000
    assert p["gross_profit"] == 750000 and p["payroll"] == 200000 and p["owner_out"] == 500000 and p["owner_in"] == 900000
    assert p["margin"] == round(450000 * 100 / 1_050_000, 1)
    assert p["by_category"][0] == {"category": "Закуп цветов", "amount": 300000}


def test_settings_validation():
    clean, err = fin.validate_settings({"income_tax_rate": "3,5", "mrp": "4325", "regime": "general", "ipn": 99})
    assert clean == {"income_tax_rate": 3.5, "mrp": 4325, "regime": "general"} and set(err) == {"ipn"}


# ---------------- API ----------------
@pytest.fixture(scope="module")
def dirc(server):
    c = Client(server)
    r = c.post("/api/auth/demo", {"role": "director"}, expect=200).json()
    assert r["user"]["role"] == "director"
    c.token = r["token"]
    return c


@pytest.fixture(scope="module")
def mgr2(server):
    c = Client(server)
    c.token = c.post("/api/auth/demo", {"role": "manager"}, expect=200).json()["token"]
    return c


def test_finance_is_director_only(server, dirc, mgr2):
    flor = Client(server)
    flor.token = flor.post("/api/auth/demo", {"role": "florist"}, expect=200).json()["token"]
    for c in (mgr2, flor):
        for p in ("/api/fin/overview", "/api/fin/entries", "/api/fin/payroll", "/api/fin/taxes", "/api/fin/report", "/api/fin/staff", "/api/fin/meta"):
            assert c.get(p).status_code == 403, p
        assert c.post("/api/fin/entries", {"kind": "expense"}).status_code == 403
    assert Client(server).get("/api/fin/overview").status_code == 401
    # директор видит и операционные разделы менеджера
    for p in ("/api/orders", "/api/clients", "/api/stock", "/api/team", "/api/events"):
        dirc.get(p, expect=200)


def test_overview_has_demo_history(server, dirc):
    today = date.fromisoformat(requests.get(server + "/api/config").json()["today"])
    prev = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    o = dirc.get("/api/fin/overview", month=prev, expect=200).json()
    p = o["pnl"]
    assert p["revenue"] > 0 and p["orders"] > 0 and p["expenses"] > 0 and p["payroll"] > 0
    assert p["profit"] == p["income"] - p["expenses"]
    assert len(o["days"]) >= 28 and sum(d["revenue"] for d in o["days"]) == p["revenue"]
    assert sum(ch["revenue"] for ch in o["channels"]) == p["revenue"]
    cur = dirc.get("/api/fin/overview", expect=200).json()
    assert cur["recurring"]["pending"] == 4  # аренда и др. за текущий месяц ещё не проведены
    assert dirc.get("/api/fin/overview", month="2026-99").status_code == 422


def test_entries_crud(server, dirc):
    m = dirc.get("/api/fin/meta", expect=200).json()
    assert "Аренда" in m["expense_cats"] and m["settings"]["mrp"] == 4325
    bad = dirc.post("/api/fin/entries", {"kind": "expense", "category": "Нет такой", "amount": "-1"}, expect=422).json()["error"]["fields"]
    assert {"category", "amount"} <= set(bad)
    assert dirc.post("/api/fin/entries", {"kind": "income", "category": "Аренда", "amount": 100}).status_code == 422  # категория расхода
    e = dirc.post("/api/fin/entries", {"kind": "expense", "category": "Реклама и маркетинг", "amount": "15 000", "account": "Kaspi",
                                        "note": "<script>x</script>"}, expect=201).json()["entry"]
    assert e["amount"] == 15000 and e["source"] == "manual" and e["note"] == "<script>x</script>"
    lst = dirc.get("/api/fin/entries", kind="expense", category="Реклама и маркетинг", expect=200).json()
    assert any(x["id"] == e["id"] for x in lst["entries"]) and all(x["kind"] == "expense" for x in lst["entries"])
    dirc.call("DELETE", f"/api/fin/entries/{e['id']}", expect=200)
    assert dirc.call("DELETE", f"/api/fin/entries/{e['id']}").status_code == 404


def test_recurring_post_once(server, dirc):
    r = dirc.post("/api/fin/recurring", {"name": "Охрана", "category": "Прочие расходы", "amount": 20000, "pay_day": 31}).json()
    assert "pay_day" in r["error"]["fields"]
    item = dirc.post("/api/fin/recurring", {"name": "Охрана", "category": "Прочие расходы", "amount": 20000, "pay_day": 12}, expect=201).json()["item"]
    month = "2030-01"
    e = dirc.post(f"/api/fin/recurring/{item['id']}/post", {"month": month}, expect=200).json()["entry"]
    assert e["day"] == "2030-01-12" and e["amount"] == 20000
    assert dirc.post(f"/api/fin/recurring/{item['id']}/post", {"month": month}).json()["error"]["code"] == "posted"
    allp = dirc.post("/api/fin/recurring/post-all", {"month": month}, expect=200).json()
    assert allp["posted"] == 4  # остальные 4 демо-платежа, охрана уже проведена
    assert dirc.post("/api/fin/recurring/post-all", {"month": month}, expect=200).json()["posted"] == 0
    dirc.patch(f"/api/fin/recurring/{item['id']}", {"active": False, "amount": 25000}, expect=200)
    items = dirc.get("/api/fin/recurring", month=month, expect=200).json()["items"]
    ohr = next(i for i in items if i["id"] == item["id"])
    assert not ohr["active"] and ohr["amount"] == 25000 and ohr["posted_id"]


def test_payroll_flow(server, dirc):
    staff = dirc.get("/api/fin/staff", expect=200).json()
    assert len(staff["staff"]) == 3 and any(u["role"] == "florist" for u in staff["users"])
    new = dirc.post("/api/fin/staff", {"name": "Стажёр", "position": "Помощник", "salary": "100000", "percent": "1", "percent_base": "all"}, expect=201).json()["staff"]
    assert new["salary"] == 100000 and new["percent"] == 1.0
    assert dirc.post("/api/fin/staff", {"name": "", "salary": -1}).status_code == 422
    today = date.fromisoformat(requests.get(server + "/api/config").json()["today"])
    month = today.strftime("%Y-%m")
    p = dirc.get("/api/fin/payroll", month=month, expect=200).json()
    draft = [r for r in p["rows"] if not r["saved"]]
    assert len(draft) == 4 and all(r["status"] == "draft" for r in draft)
    st = next(r for r in draft if r["staff_id"] == new["id"])
    assert st["bonus"] == round(p["revenue"] * 0.01)
    items = [{"staff_id": r["staff_id"], "extra": 10000 if r["staff_id"] == new["id"] else 0, "penalty": 0} for r in draft]
    dirc.post("/api/fin/payroll/accrue", {"month": month, "items": items}, expect=200)
    p = dirc.get("/api/fin/payroll", month=month).json()
    row = next(r for r in p["rows"] if r["staff_id"] == new["id"])
    assert row["saved"] and row["status"] == "accrued" and row["extra"] == 10000 and row["gross"] == 100000 + row["bonus"] + 10000
    paid = dirc.post(f"/api/fin/payroll/{row['id']}/pay", {"account": "Kaspi"}, expect=200).json()["payroll"]
    assert paid["status"] == "paid"
    assert dirc.post(f"/api/fin/payroll/{row['id']}/pay", {}).json()["error"]["code"] == "paid"
    assert dirc.call("DELETE", f"/api/fin/payroll/{row['id']}").status_code == 409
    ent = dirc.get("/api/fin/entries", month=month, category="Зарплата").json()["entries"]
    e = next(x for x in ent if x["ref_id"] == row["id"])
    assert e["amount"] == row["net"] and e["source"] == "payroll"
    assert dirc.call("DELETE", f"/api/fin/entries/{e['id']}").json()["error"]["code"] == "payroll"
    tax = next(x for x in dirc.get("/api/fin/entries", month=month, category="Налоги и взносы с ФОТ").json()["entries"] if x["ref_id"] == row["id"])
    assert tax["amount"] == row["withheld"] + row["employer"]
    # повторное начисление не трогает выплаченное
    dirc.post("/api/fin/payroll/accrue", {"month": month, "items": [{"staff_id": new["id"], "extra": 999999}]}, expect=200)
    again = next(r for r in dirc.get("/api/fin/payroll", month=month).json()["rows"] if r["staff_id"] == new["id"])
    assert again["extra"] == 10000
    # неоплаченное начисление можно удалить
    other = next(r for r in p["rows"] if r["status"] == "accrued" and r["id"] != row["id"])
    dirc.call("DELETE", f"/api/fin/payroll/{other['id']}", expect=200)


def test_taxes_and_settings(server, dirc):
    t = dirc.get("/api/fin/taxes", period="half", expect=200).json()
    assert t["regime"] == "simplified" and t["rate"] == 4.0
    assert t["tax"] == round(t["income"] * 0.04) and t["due"] == t["tax"] - t["paid"]
    assert t["deadlines"] and t["payroll"]["total"] >= 0
    dirc.post("/api/fin/taxes/pay", {"period": "half", "amount": 1000, "account": "Kaspi"}, expect=201)
    t2 = dirc.get("/api/fin/taxes", period="half").json()
    assert t2["paid"] == t["paid"] + 1000
    assert dirc.get("/api/fin/taxes", period="week").status_code == 422
    # ставки в общей демо-студии менять нельзя; в своей студии — можно
    assert dirc.patch("/api/fin/settings", {"income_tax_rate": "3"}).json()["error"]["code"] == "demo_readonly"
    own = new_studio(server)
    own.post("/api/fin/entries", {"kind": "income", "category": "Продажи вне CRM", "amount": 100000, "account": "Kaspi"}, expect=201)
    t3 = own.get("/api/fin/taxes", period="half").json()
    assert own.patch("/api/fin/settings", {"income_tax_rate": 200}).status_code == 422
    s = own.patch("/api/fin/settings", {"income_tax_rate": "3", "regime": "simplified"}, expect=200).json()["settings"]
    assert s["income_tax_rate"] == 3.0 and s["mrp"] == 4325
    assert own.get("/api/fin/taxes", period="half").json()["tax"] == round(t3["income"] * 0.03) == 3000


def test_report_and_export(server, dirc):
    today = date.fromisoformat(requests.get(server + "/api/config").json()["today"])
    r = dirc.get("/api/fin/report", year=today.year, expect=200).json()
    assert len(r["months"]) == 12
    assert r["total"]["revenue"] == sum(m["revenue"] for m in r["months"])
    assert r["total"]["profit"] == sum(m["profit"] for m in r["months"])
    assert dirc.get("/api/fin/report", year="abc").status_code == 422
    x = dirc.get("/api/fin/export", **{"from": f"{today.year}-01-01", "to": f"{today.year}-12-31"}, expect=200).json()
    assert x["entries"]
    assert dirc.get("/api/fin/export", **{"from": "2026-12-01", "to": "2026-01-01"}).status_code == 422


def test_stock_receive_with_cost(server, dirc, mgr2):
    item = mgr2.get("/api/stock").json()["items"][0]
    assert mgr2.post(f"/api/stock/{item['id']}/receive", {"qty": 5, "cost": "abc"}).status_code == 422
    mgr2.post(f"/api/stock/{item['id']}/receive", {"qty": 5, "cost": "12 345"}, expect=200)
    ent = dirc.get("/api/fin/entries", kind="expense").json()["entries"]
    assert any(e["source"] == "stock" and e["amount"] == 12345 for e in ent)


def test_director_team_rules(server):
    dirc = new_studio(server)
    m = dirc.post("/api/team", {"name": "Менеджер", "email": f"m-{uuid.uuid4().hex[:8]}@example.kz", "password": "password123", "role": "manager"}, expect=201).json()["user"]
    mgr2 = Client(server)
    mgr2.token = mgr2.post("/api/auth/login", {"email": m["email"], "password": "password123"}, expect=200).json()["token"]
    assert mgr2.post("/api/team", {"name": "Дир", "email": "dir2@example.kz", "password": "password123", "role": "director"}).status_code == 422
    u = dirc.post("/api/team", {"name": "Финансист", "email": f"fin-{uuid.uuid4().hex[:8]}@example.kz", "password": "password123", "role": "director"}, expect=201).json()["user"]
    assert u["role"] == "director"
    assert mgr2.post(f"/api/team/{u['id']}/active", {"active": False}).status_code == 403
    dirc.post(f"/api/team/{u['id']}/active", {"active": False}, expect=200)


def test_new_studio_owner_is_director_and_isolated(server, dirc):
    anon = Client(server)
    r = anon.post("/api/auth/register", {"studio": "Финансы Б", "name": "Владелец", "email": "owner.b@studio.kz", "password": "longpassword"}, expect=201).json()
    assert r["user"]["role"] == "director"
    anon.token = r["token"]
    o = anon.get("/api/fin/overview", expect=200).json()
    assert o["pnl"]["revenue"] == 0 and o["pnl"]["expenses"] == 0 and o["unpaid"] == []
    assert anon.get("/api/fin/staff").json()["staff"] == []
    assert anon.get("/api/fin/entries").json()["entries"] == []
    demo_entry = dirc.get("/api/fin/entries").json()["entries"][0]["id"]
    assert anon.call("DELETE", f"/api/fin/entries/{demo_entry}").status_code == 404
    assert anon.get("/api/fin/meta").json()["settings"]["income_tax_rate"] == 4.0
