"""Касса: оплата в заказе появляется в поступлениях дня, отметка «чек выбит», сверка с отчётом кассы, переход по дням,
телефон, флорист без доступа. Запуск: bash scripts/devserver.sh && python3 e2e/cash.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/cash")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


def api(pg, method, path, body=None):
    return pg.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1366, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
    demo(pg, "manager")
    check("в меню менеджера есть «Касса»", pg.locator('.side [data-nav="cash"]').is_visible())

    # оплата в заказе → поступление в кассе
    o = api(pg, "GET", "/orders?date=all")["json"]["orders"]
    unpaid = next(x for x in o if x["status"] != "cancelled" and x["paid"] < x["price"] and x["price"] > 0)
    left = unpaid["price"] - unpaid["paid"]
    r = api(pg, "PATCH", f"/orders/{unpaid['id']}", {"paid": unpaid["price"], "pay_method": "Наличные", "base_rev": unpaid["rev"]})
    check("оплата принята в заказе", r["status"] == 200, r)
    pg.click('.side [data-nav="cash"]'); pg.wait_for_selector("text=Поступления")
    row = pg.locator("table.c-pays tr", has_text=f"№{unpaid['number']}").last
    check("поступление видно в кассе со способом и суммой", row.count() and "Наличные" in row.inner_text() and f"{left:,}".replace(",", " ") in norm(row.inner_text()), norm(row.inner_text()) if row.count() else "нет строки")
    tot_before = norm(pg.locator(".kpi").first.inner_text())

    # отметка о чеке
    n0 = pg.locator("[data-rc][data-v='']").count()
    row.locator("[data-rc]").click(); pg.wait_for_timeout(700)
    row = pg.locator("table.c-pays tr", has_text=f"№{unpaid['number']}").last
    check("отметка «Чек выбит» ставится", "Чек выбит" in row.inner_text() and pg.locator("[data-rc][data-v='']").count() == n0 - 1)
    row.locator("[data-rc]").click(); pg.wait_for_timeout(700)
    check("отметку можно снять", pg.locator("[data-rc][data-v='']").count() == n0)

    # сверка: наличных в кассе на 500 меньше
    cash_total = api(pg, "GET", "/cash")["json"]["totals"].get("Наличные", 0)
    pg.fill('.c-sum[data-m="Наличные"]', str(cash_total - 500)); pg.fill("#c-note", "Z-отчёт №7"); pg.click("#c-save")
    pg.wait_for_selector("text=Сверку сохранил")
    check("расхождение по наличным показано", [norm(t) for t in pg.locator("td.neg").all_inner_texts()] == ["−500 ₸"] and "расхождение" in pg.locator(".kpi").nth(2).inner_text())
    pg.fill('.c-sum[data-m="Наличные"]', str(cash_total)); pg.click("#c-save"); pg.wait_for_timeout(800)
    check("после исправления — сходится", pg.locator("td.neg").count() == 0 and "сходится" in pg.locator(".kpi").nth(2).inner_text())
    check("комментарий сверки сохранён", pg.input_value("#c-note") == "Z-отчёт №7")
    pg.screenshot(path=f"{OUT}/desktop.png", full_page=True)

    # дни
    pg.click("[data-mv='-1']"); pg.wait_for_selector("#c-today")
    check("переход на вчера", norm(pg.locator(".month-nav b").inner_text()) == "Вчера")
    pg.click("#c-today"); pg.wait_for_timeout(500)
    pg.click("[data-mv='1']"); pg.wait_for_timeout(500)
    check("в будущее не уходит", norm(pg.locator(".month-nav b").inner_text()) == "Сегодня")
    check("итог дня не изменился от переходов", norm(pg.locator(".kpi").first.inner_text()) == tot_before)

    # флорист
    fl = b.new_page(); demo(fl, "florist")
    check("флорист: касса закрыта на сервере", api(fl, "GET", "/cash")["status"] == 403)
    check("флорист: «Кассы» нет в меню", fl.locator('[data-nav="cash"]').count() == 0)

    # телефон директора
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "director"); ph.goto(BASE + "/#cash"); ph.wait_for_selector("text=Поступления")
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("телефон: без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.goto(BASE + "/#more"); ph.wait_for_selector(".list-row")
    check("телефон: «Касса» в разделе «Ещё»", ph.locator('.list-row[href="#cash"]').count() == 1)
    ph.goto(BASE + "/#cash"); ph.wait_for_selector("text=Поступления"); ph.screenshot(path=f"{OUT}/phone.png", full_page=True)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
