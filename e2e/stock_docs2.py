"""Остатки этапа 3: дата накладной, отмена накладной директором (PRD-1), отчёт «Потери» и горизонт резерва (PRD-2).
Запуск: bash scripts/devserver.sh && python3 e2e/stock_docs2.py"""
import os
import re
import sys
import uuid
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/stock_docs2")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def demo(p_, role):
    p_.goto(BASE + "/#login"); p_.evaluate("localStorage.clear()"); p_.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    p_.click(f"#d-{role}"); p_.wait_for_selector(".shell")


def api(p_, method, path, body=None):
    return p_.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def stock(p_):
    return {i["name"]: i for i in api(p_, "GET", "/stock")["json"]["items"]}


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u00a0", " ").replace("\u202f", " "))


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errs = []
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")

    # 1) накладная задним числом
    mg = ctx.new_page(); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")
    t = date.fromisoformat(mg.evaluate("S.today")); y = (t - timedelta(days=2)).isoformat()
    before = stock(mg); rose = before["Розы красные"]
    mg.goto(BASE + "/#receive"); mg.wait_for_selector("[data-q]")
    check("дата накладной: сегодня, не позже сегодня", mg.input_value("#rc-date") == t.isoformat() and mg.get_attribute("#rc-date", "max") == t.isoformat())
    row = mg.locator(".rcv-row", has_text="Розы красные")
    row.locator("[data-q]").fill("40"); row.locator("[data-c]").fill("500")
    mg.fill("#rc-num", "E2E-D2"); mg.fill("#rc-why", "Тест"); mg.fill("#rc-date", y)
    mg.screenshot(path=f"{OUT}/receive_date.png")
    mg.click("#rc-save"); mg.wait_for_selector(".stock-h")
    check("проведено: +40 роз", stock(mg)["Розы красные"]["qty"] == rose["qty"] + 40)
    mg.click("#docsBox summary"); mg.wait_for_selector("#docs .list-row")
    d0 = norm(mg.locator("#docs .list-row").first.inner_text())
    check("журнал: дата документа", "Накладная №E2E-D2" in d0 and "от " in d0, d0)
    check("менеджер не может отменить накладную", mg.locator("[data-dcancel]").count() == 0)
    doc = api(mg, "GET", "/stock/docs")["json"]["docs"][0]
    check("менеджер: API отмены — 403", api(mg, "POST", f"/stock/docs/{doc['id']}/cancel", {"reason": "x"})["status"] == 403)

    # 2) директор отменяет накладную
    dr = ctx.new_page(); dr.on("pageerror", lambda e: errs.append(str(e)))
    demo(dr, "director")
    ent = [e for e in api(dr, "GET", f"/fin/entries?kind=expense&month={y[:7]}")["json"]["entries"] if e.get("ref_id") == doc["id"]]
    check("расход «Закуп» датой накладной", len(ent) == 1 and ent[0]["day"] == y and ent[0]["amount"] == 20000, ent)
    dr.goto(BASE + "/#stock"); dr.wait_for_selector(".stock-h"); dr.click("#docsBox summary"); dr.wait_for_selector("[data-dcancel]")
    dr.locator(f"[data-dcancel='{doc['id']}']").click(); dr.wait_for_selector("#dc-r")
    check("окно отмены объясняет последствия", "расход «Закуп цветов» на 20 000 ₸" in norm(dr.inner_text(".modal")))
    dr.locator(".modal button", has_text="Отменить накладную").click(); dr.wait_for_timeout(300)
    check("без причины — ошибка", "причину" in dr.inner_text("#merr"))
    dr.fill("#dc-r", "Провели дважды"); dr.locator(".modal button", has_text="Отменить накладную").click()
    dr.wait_for_selector(".badge.b-cancelled")
    check("накладная помечена «Отменена» с причиной", "Провели дважды" in dr.inner_text("#docs .list-row >> nth=0"))
    check("остаток вернулся", stock(dr)["Розы красные"]["qty"] == rose["qty"])
    check("расход удалён", not [e for e in api(dr, "GET", f"/fin/entries?kind=expense&month={y[:7]}")["json"]["entries"] if e.get("ref_id") == doc["id"]])

    # 3) «Потери» за месяц
    tul = stock(mg)["Тюльпаны"]
    api(mg, "POST", "/stock/receive-batch", {"idem": uuid.uuid4().hex, "rows": [{"item_id": tul["id"], "qty": 10, "cost": 300}]})
    api(mg, "POST", "/stock/writeoff-batch", {"idem": uuid.uuid4().hex, "reason": "Увяли", "rows": [{"item_id": tul["id"], "qty": 4}]})
    mg.goto(BASE + "/#stock"); mg.wait_for_selector("a[href='#losses']"); mg.click("a[href='#losses']"); mg.wait_for_selector(".kpis, .empty")
    rep = api(mg, "GET", "/stock/losses")["json"]
    txt = norm(mg.inner_text("#view"))
    check("отчёт: итог как на сервере", rep["total"] >= 1200 and f"{rep['total']:,}".replace(",", " ") + " ₸" in txt, (rep["total"], txt[:200]))
    check("отчёт: причина «Увяли», тюльпаны 4 шт на 1 200 ₸", "Увяли" in txt and "Тюльпаны — 4 шт" in txt and "1 200 ₸" in txt, txt[:400])
    check("отмена накладной — не потеря", "Отмена накладной" not in txt)
    mg.screenshot(path=f"{OUT}/losses.png", full_page=True)
    mg.click(".month-nav [data-mv='-1']"); mg.wait_for_timeout(800)
    check("прошлый месяц — свой отчёт", mg.locator(".month-nav b").inner_text() != "" and (api(mg, "GET", f"/stock/losses?month={(t.replace(day=1) - timedelta(days=1)).strftime('%Y-%m')}")["json"]["groups"] == []) == (mg.locator(".empty").count() == 1))

    # 4) горизонт резерва (директор)
    far = api(mg, "POST", "/orders", {"name": "Резерв далеко", "phone": "+77015550202", "addr": "ул. Абая 2", "due_date": (t + timedelta(days=20)).isoformat(),
                                       "due_time": "12:00", "channel": "WhatsApp", "items": "", "lines": [{"item_id": tul["id"], "qty": 5}], "price": 5000, "confirm_duplicate": True})
    check("заказ на +20 дней создан", far["status"] == 201, far)
    r_all = stock(dr)["Тюльпаны"]["reserved"]
    check("по умолчанию заказ на +20 дней в резерве", r_all >= 5, r_all)
    dr.goto(BASE + "/#stock"); dr.wait_for_selector("#resDays")
    check("директор видит настройку резерва: «все открытые заказы»", dr.input_value("#resDays") == "")
    dr.select_option("#resDays", "7")
    check("в демо-студии менять нельзя — сообщение и прежнее значение", dr.wait_for_selector(".toast:has-text('В демо-студии нельзя')") is not None and dr.input_value("#resDays") == "")
    check("менеджер не видит настройку резерва", mg.goto(BASE + "/#stock") or (mg.wait_for_selector(".stock-h") and mg.locator("#resDays").count() == 0))

    # 5) телефон
    ph = br.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager")
    for h in ("#losses", "#receive"):
        ph.goto(BASE + "/" + h); ph.wait_for_selector(".page-head, h1"); ph.wait_for_timeout(600)
        w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        check(f"телефон {h}: без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.screenshot(path=f"{OUT}/phone_receive.png", full_page=True)
    check("нет ошибок на странице", not errs, errs[:3])
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
