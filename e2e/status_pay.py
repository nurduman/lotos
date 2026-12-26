"""Статусы и оплата (отзыв 26.12): способ оплаты кнопками и понятная предоплата в форме; менеджер сам отмечает «Букет собран»;
недоплаченный заказ закрывается через окно доплаты или «с долгом» с причиной; на телефоне окно удобно нажимать.
Запуск: bash scripts/devserver.sh && python3 e2e/status_pay.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/status_pay")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


def api(pg, method, path, body=None):
    return pg.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def wait_status(pg, oid, st, ms=8000):
    for _ in range(ms // 200):
        if api(pg, "GET", f"/orders/{oid}")["json"]["order"]["status"] == st:
            return True
        pg.wait_for_timeout(200)
    return False


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900}); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")

    # 1) форма: предоплата и способ кнопкой — понятно, что деньги запишутся при сохранении
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#f-price")
    check("форма: способы оплаты кнопками в ряд", mg.locator("#form [data-pm]").count() == 4)
    mg.fill("#f-price", "38500"); mg.fill("#f-paid", "5000")
    check("форма: без способа — подсказка выбрать", "Выберите, как оплатили" in mg.inner_text("#paysum"))
    mg.click('#form [data-pm="Kaspi"]')
    t = mg.inner_text("#paysum")
    check("форма: «запишется получено 5 000 · Kaspi» и остаток", "запишется" in t and "Kaspi" in t and "33" in t, t)
    check("форма: способ сохранён в поле", mg.eval_on_selector("#f-pay_method", "e => e.value") == "Kaspi")
    mg.click('#form [data-pm="Kaspi"]')
    check("форма: повторное нажатие снимает выбор", mg.eval_on_selector("#f-pay_method", "e => e.value") == "")
    mg.screenshot(path=f"{OUT}/form_pay.png")

    # заказ с предоплатой
    day = api(mg, "GET", "/config")["json"]["today"]
    o = api(mg, "POST", "/orders", {"name": "Дана", "phone": "+77015556677", "addr": "Абая 5", "due_date": day, "due_time": "17:00", "items": "Пионы 15 шт",
                                    "price": 38500, "paid": 5000, "pay_method": "Kaspi", "confirm_duplicate": True})["json"]["order"]

    # 2) «Букет собран» — менеджер сам
    mg.goto(BASE + f"/#order/{o['id']}"); mg.wait_for_selector('[data-act="ready"]')
    mg.click('[data-act="ready"]'); mg.wait_for_selector(".modal")
    check("«Букет собран»: спрашивает и объясняет", "собран?" in mg.inner_text(".modal h2") and "собрали сами" in mg.inner_text(".modal"))
    mg.locator("#m-actions .pri").click()
    check("заказ собран без флориста", wait_status(mg, o["id"], "ready"))

    # 3) закрыть: окно доплаты
    mg.wait_for_selector('[data-act="done"]'); mg.click('[data-act="done"]'); mg.wait_for_selector("#cl-amt")
    check("закрытие: «оплачен не полностью», остаток 33 500", "оплачен не полностью" in mg.inner_text(".modal h2") and mg.input_value("#cl-amt") == "33500")
    check("закрытие: кнопка «Принять 33 500 ₸ и закрыть»", "Принять 33" in mg.inner_text("#m-actions .pri") and "и закрыть" in mg.inner_text("#m-actions .pri"))
    mg.fill("#cl-amt", "30000")
    check("меньше остатка — просит причину", mg.is_visible("#cl-reason") and "остаток в долг" in mg.inner_text("#m-actions .pri"))
    mg.locator("#m-actions .pri").click(); mg.wait_for_timeout(300)
    check("без причины не закрывает", "почему" in mg.inner_text("#merr") and api(mg, "GET", f"/orders/{o['id']}")["json"]["order"]["status"] == "ready")
    mg.fill("#cl-amt", "33500"); mg.click('[data-cpm="Наличные"]')
    check("полная доплата — причина не нужна, подсказка убрана", not mg.is_visible("#cl-reason") and not mg.inner_text("#merr").strip())
    mg.screenshot(path=f"{OUT}/close_modal.png")
    mg.locator("#m-actions .pri").click()
    check("закрыт с доплатой", wait_status(mg, o["id"], "done"))
    od = api(mg, "GET", f"/orders/{o['id']}")["json"]
    check("оплачено полностью, доплата наличными в истории", od["order"]["paid"] == 38500 and any("Принята доплата 33" in e["text"] and "Наличные" in e["text"] for e in od["events"]))
    cash = api(mg, "GET", f"/cash?day={day}")["json"]
    check("доплата попала в кассу", any(x["order_id"] == o["id"] and x["amount"] == 33500 and x["method"] == "Наличные" for x in cash["items"]))

    # 4) закрыть с долгом
    o2 = api(mg, "POST", "/orders", {"name": "Ерлан", "phone": "+77016667788", "addr": "Абая 6", "due_date": day, "due_time": "19:00", "items": "Розы 25",
                                     "price": 20000, "confirm_duplicate": True})["json"]["order"]
    api(mg, "POST", f"/orders/{o2['id']}/status", {"status": "ready"})
    mg.goto(BASE + f"/#order/{o2['id']}"); mg.wait_for_selector('[data-act="done"]'); mg.click('[data-act="done"]'); mg.wait_for_selector("#cl-amt")
    mg.fill("#cl-amt", "0"); mg.fill("#cl-reason", "доплатит в пятницу")
    check("ноль — «Закрыть с долгом»", mg.inner_text("#m-actions .pri").strip() == "Закрыть с долгом")
    mg.locator("#m-actions .pri").click()
    check("закрыт с долгом", wait_status(mg, o2["id"], "done"))
    ev = api(mg, "GET", f"/orders/{o2['id']}")["json"]["events"]
    check("в истории: долг и причина", any("Закрыт с долгом 20" in e["text"] and "доплатит в пятницу" in e["text"] for e in ev))

    # 5) телефон: окно доплаты
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager")
    o3 = api(ph, "POST", "/orders", {"name": "Айжан", "phone": "+77017778899", "addr": "Абая 7", "due_date": day, "due_time": "20:00", "items": "Тюльпаны",
                                     "price": 9000, "paid": 2000, "pay_method": "Карта", "confirm_duplicate": True})["json"]["order"]
    api(ph, "POST", f"/orders/{o3['id']}/status", {"status": "ready"})
    ph.goto(BASE + f"/#order/{o3['id']}"); ph.wait_for_selector('[data-act="done"]'); ph.click('[data-act="done"]'); ph.wait_for_selector("#cl-amt")
    hs = ph.evaluate("[...document.querySelectorAll('[data-cpm], #m-actions button')].map(e => e.getBoundingClientRect().height)")
    check("телефон: кнопки окна не меньше 44 px", min(hs) >= 44, hs)
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check("телефон: без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.screenshot(path=f"{OUT}/phone_close.png")
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
