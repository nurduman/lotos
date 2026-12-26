"""Форма заказа по отзыву 26.12 (этап 2): время цифрами, поиск цветка по любой части и другим названиям,
упаковка уровнями с ценой, цена букета по умолчанию расчётная, «Изменить цену» — своя или скидка %, всё видно в истории.
Запуск: bash scripts/devserver.sh && python3 e2e/order_form2.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/order_form2")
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


def opts(pg):
    pg.wait_for_timeout(150)
    return pg.evaluate("[...document.querySelectorAll('.pick-list:not(.hide) [role=option] b')].map(b => b.childNodes[0].textContent)")


def wait_val(pg, sel, want, ms=4000):
    for _ in range(ms // 100):
        if pg.input_value(sel) == want:
            return True
        pg.wait_for_timeout(100)
    return False


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900}); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#f-due_time")

    # 1) время цифрами
    mg.fill("#f-due_time", "18"); mg.locator("#f-due_time").blur()
    check("время: «18» → 18:00", mg.input_value("#f-due_time") == "18:00", mg.input_value("#f-due_time"))
    mg.fill("#f-due_time", ""); mg.type("#f-due_time", "1830")
    check("время: «1830» → 18:30 сразу", mg.input_value("#f-due_time") == "18:30", mg.input_value("#f-due_time"))
    mg.fill("#f-due_time", "930"); mg.locator("#f-due_time").blur()
    check("время: «930» → 09:30", mg.input_value("#f-due_time") == "09:30")
    check("время: цифровая клавиатура", mg.get_attribute("#f-due_time", "inputmode") == "numeric")
    mg.click('[data-tm="15:00"]')
    check("время: быстрая кнопка 15:00", mg.input_value("#f-due_time") == "15:00")

    # 2) поиск цветка
    mg.click("#line-add"); inp = mg.locator("#lines-box [data-li=item]").last
    inp.type("гв")
    check("поиск: «гв» → Гвоздики", opts(mg)[:1] == ["Гвоздики"], opts(mg))
    inp.fill(""); inp.type("диантус")
    check("поиск по другому названию: «диантус» → Гвоздики", opts(mg) == ["Гвоздики"], opts(mg))
    check("подсказка показывает другие названия", "диантус" in mg.inner_text(".pick-list:not(.hide)"))
    inp.fill(""); inp.type("роз бел")
    check("поиск по частям слов: «роз бел» → Розы белые", opts(mg) == ["Розы белые"], opts(mg))
    inp.fill(""); inp.type("пион")
    mg.keyboard.press("Enter")
    check("Enter выбирает, фокус на количестве", inp.input_value() == "Пионы" and mg.evaluate("document.activeElement.dataset.li") == "qty")
    mg.keyboard.type("10")
    check("цена: расчётная 25 000 ₸ сразу в поле", wait_val(mg, "#f-price", "25000"), mg.input_value("#f-price"))
    check("цена: поле закрыто от случайной правки", mg.get_attribute("#f-price", "readonly") is not None)

    # 3) упаковка уровнем
    check("упаковка: текстового поля нет", mg.locator("#f-pack").count() == 0)
    mg.click('[data-pack="1500"]')
    check("упаковка 1 500 ₸ входит в цену: 26 500", wait_val(mg, "#f-price", "26500"), mg.input_value("#f-price"))
    t = mg.inner_text("#price-hint")
    check("подсказка: цветы + упаковка = расчётная", "упаковка" in t and "26" in t, t)
    mg.screenshot(path=f"{OUT}/form_auto.png")

    # 4) «Изменить цену»: скидка %
    mg.click("#price-change")
    check("«Изменить цену» открывает правку", mg.get_attribute("#f-price", "readonly") is None and mg.locator("#price-pct").count() == 1)
    mg.fill("#price-pct", "10")
    check("скидка 10 % → 23 850", mg.input_value("#f-price") == "23850", mg.input_value("#f-price"))
    check("видно «скидка −10 %»", "скидка" in mg.inner_text("#price-hint") and "10" in mg.inner_text("#price-hint"))
    mg.click("#price-reset")
    check("«Вернуть расчётную» → 26 500", wait_val(mg, "#f-price", "26500"))
    mg.click("#price-change"); mg.fill("#f-price", "25000")
    mg.locator("#lines-box [data-li=qty]").last.fill("12")
    mg.wait_for_timeout(300)
    check("своя цена не перезаписывается составом", mg.input_value("#f-price") == "25000", mg.input_value("#f-price"))

    # сохраняем заказ
    mg.fill("#f-name", "Сауле"); mg.fill("#f-phone", "+77015550011")
    mg.click('[data-day="1"]'); mg.fill("#ap-street", "ул. Цветочная"); mg.fill("#ap-house", "7")
    mg.wait_for_timeout(300)
    mg.click("#save")
    for _ in range(60):
        if "#order/" in mg.url:
            break
        if mg.locator(".modal button", has_text="Это другой заказ").count():
            mg.locator(".modal button", has_text="Это другой заказ").first.click()
        mg.wait_for_timeout(200)
    check("заказ сохранён", "#order/" in mg.url, mg.url)
    oid = mg.url.split("#order/")[1]
    od = api(mg, "GET", f"/orders/{oid}")["json"]
    o = od["order"]
    check("сохранено: время, упаковка 1 500, цена 25 000", o["due_time"] == "15:00" and o["pack_price"] == 1500 and o["price"] == 25000, (o["due_time"], o.get("pack_price"), o["price"]))
    check("расчётная = 12 пионов + упаковка = 31 500", o["calc_price"] == 31500, o.get("calc_price"))
    ev = " ".join(e["text"] for e in od["events"])
    check("в истории: цена вместо расчётной со скидкой", "вместо расчётной 31" in ev and "скидка" in ev, ev)

    # правка: своя цена сохраняется, режим «своя»
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#f-price")
    mg.wait_for_timeout(500)
    check("правка: своя цена не сбросилась", mg.input_value("#f-price") == "25000" and mg.locator("#price-reset").count() == 1)
    check("правка: выбран уровень упаковки", mg.get_attribute('[data-pack="1500"]', "aria-pressed") == "true")

    # 5) склад: другие названия
    mg.goto(BASE + "/#stock"); mg.wait_for_selector("[data-price]")
    check("склад: другие названия видны", "также: диантус" in mg.inner_text("#list"))
    mg.click("#addItem"); mg.wait_for_selector("#na")
    nm = "Эустома " + uuid.uuid4().hex[:4]
    mg.fill("#nm", nm); mg.fill("#np", "1200"); mg.fill("#na", "лизиантус, eustoma")
    mg.locator("#m-actions .pri").click(); mg.wait_for_timeout(800)
    items = api(mg, "GET", "/stock")["json"]["items"]
    check("новая позиция с другими названиями", any(i["name"] == nm and i["aliases"] == "лизиантус, eustoma" for i in items))
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#line-add"); mg.click("#line-add")
    mg.locator("#lines-box [data-li=item]").last.type("лизиан")
    check("новая позиция находится по другому названию", opts(mg) == [nm], opts(mg))

    # 6) телефон
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + "/#new"); ph.wait_for_selector("#line-add")
    ph.click("#line-add"); ph.locator("#lines-box [data-li=item]").last.type("тюл")
    hs = ph.evaluate("[...document.querySelectorAll('.pick-list:not(.hide) [role=option]')].map(e => e.getBoundingClientRect().height)")
    check("телефон: строки подсказок не меньше 44 px", hs and min(hs) >= 44, hs)
    ph.locator(".pick-list:not(.hide) [role=option]").first.tap()
    hs = ph.evaluate("[...document.querySelectorAll('[data-pack]')].map(e => e.getBoundingClientRect().height)")
    check("телефон: кнопки упаковки не меньше 44 px", min(hs) >= 44, hs)
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check("телефон: без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.screenshot(path=f"{OUT}/phone_form.png", full_page=True)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
