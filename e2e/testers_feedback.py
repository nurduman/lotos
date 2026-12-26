"""Доработки по замечаниям тестировщиков: «Послезавтра», приход по накладной, цветы/материалы/услуги,
цена «Принять», цветные разделы и раскладка формы, проверка флориста по заказу, открытка у менеджера при передаче.
Запуск: bash scripts/devserver.sh && python3 e2e/testers_feedback.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/testers_feedback")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def wait_text(pg, sel, text, ms=8000):
    for _ in range(ms // 200):
        if any(text in norm(t) for t in pg.locator(sel).all_inner_texts()):
            return True
        pg.wait_for_timeout(200)
    return False


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


def pick(pg, box, name, qty=None):
    pg.locator(f"{box} [data-li=item]").last.type(name)
    pg.locator(f"{box} .pick-list:not(.hide) [role=option]").filter(has_text=name).first.click()
    if qty is not None:
        pg.locator(f"{box} [data-li=qty]").last.fill(str(qty))


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1440, "height": 900})
    mg.on("pageerror", lambda e: errs.append(str(e)))
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "409" not in m.text and "422" not in m.text else None)
    demo(mg, "manager"); mg.wait_for_selector("#cols")

    # 1) «Послезавтра» на доске
    check("на доске есть «Послезавтра»", mg.locator("#dates [data-d=after]").count() == 1)
    mg.click("#dates [data-d=after]")
    check("шапка: «Послезавтра, …»", wait_text(mg, ".top .sub", "Послезавтра"), mg.inner_text(".top .sub"))

    # 2) приход по накладной: много позиций разом + новая
    mg.goto(BASE + "/#stock"); mg.wait_for_selector(".stock-h")
    heads = [h.split("\n")[0] for h in mg.locator(".stock-h").all_inner_texts()]
    check("склад разделён: цветы и материалы", heads == ["Цветы и зелень", "Материалы"], heads)
    mg.click("text=Приход по накладной"); mg.wait_for_selector("[data-q]")
    check("кнопка неактивна, пока ничего не вписано", mg.locator("#rc-save").is_disabled())
    row = lambda name: mg.locator(".rcv-row", has_text=name).locator("[data-q]")
    row("Розы красные").fill("30"); row("Розы красные").press("Enter")
    focused = mg.evaluate("document.activeElement.dataset.q || ''")
    check("Enter — к следующей строке", focused != "" and focused != mg.locator(".rcv-row", has_text="Розы красные").get_attribute("data-id"))
    row("Тюльпаны").fill("50"); row("Лента атласная").fill("4")
    mg.click("#rc-add"); mg.fill("[data-nf=name]", "Эустома белая"); mg.fill("[data-nf=qty]", "20"); mg.fill("[data-nf=price]", "1200")
    mg.fill("#rc-why", "Накладная 17"); mg.fill("#rc-cost", "90000")
    check("счётчик позиций в приходе", "Позиций в приходе: 4" in mg.inner_text("#rc-sum"), mg.inner_text("#rc-sum"))
    mg.screenshot(path=f"{OUT}/receive.png", full_page=True)
    mg.click("#rc-save"); mg.wait_for_selector(".stock-h")
    check("приход проведён разом", wait_text(mg, ".toast", "Приход проведён: 4 позиции"))
    st = norm(mg.inner_text("#list"))
    check("остатки выросли, новая позиция на складе", "Эустома белая" in st, st[:300])

    # 3) форма заказа: цветные разделы, цветы/материалы/услуги, цена по кнопке «Принять»
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#form")
    colors = mg.evaluate("[...document.querySelectorAll('fieldset.sect')].map(f => getComputedStyle(f).borderTopColor)")
    check("у каждого раздела свой цвет", len(colors) == 5 and len(set(colors)) == 5, colors)
    cols = mg.evaluate("getComputedStyle(document.querySelector('#right .oform')).gridTemplateColumns.split(' ').length")
    check("компьютер: разделы в две колонки", cols == 2, cols)
    check("компьютер: сводка под перепиской", mg.locator("#osum").is_visible())
    mg.click("[data-day='2']")
    check("в форме есть «Послезавтра»", mg.input_value("#f-due_date") != "")
    mg.click("#line-add"); pick(mg, "#lines-box", "Розы красные", 10)
    mg.click("#line-add"); pick(mg, "#lines-box", "Эустома белая", 3)
    mg.click("#mat-add"); pick(mg, "#mat-box", "Бумага крафт", 1)
    check("цена сразу расчётная по цветам", mg.input_value("#f-price") == "12600", mg.input_value("#f-price"))
    check("по цветам: 10×900 + 3×1200 = 12 600 (бумага не входит)", wait_text(mg, "#lines-sum", "По цветам: 12 600 ₸"), norm(mg.inner_text("#lines-sum")))
    check("цена закрыта, рядом «Изменить цену»", mg.get_attribute("#f-price", "readonly") is not None and mg.locator("#price-change").count() == 1)
    mg.click("#price-change"); mg.fill("#f-price", "14000")
    check("своя цена: видно наценку", wait_text(mg, "#price-hint", "наценка +11,1 % (+1 400 ₸)"), norm(mg.inner_text("#price-hint")))
    mg.fill("#f-services", "Доставка за город")
    mg.fill("#f-name", "Тест Отзывов"); mg.fill("#f-phone", "+7 701 444 55 66"); mg.fill("#f-due_time", "12:00")
    mg.fill("#ap-street", "ул. Достык"); mg.fill("#ap-house", "5")
    mg.fill("#f-card", "С юбилеем!")
    mg.wait_for_timeout(300)
    check("сводка: цена с наценкой", "14 000 ₸" in norm(mg.inner_text("#osum")) and "наценка" in mg.inner_text("#osum"), norm(mg.inner_text("#osum")))
    mg.screenshot(path=f"{OUT}/new_order.png")
    mg.click("#save-send"); mg.wait_for_selector("#details", timeout=15000)
    det = norm(mg.inner_text("#details"))
    check("в заказе: услуги и цена по цветам", "Доставка за город" in det and "По цветам: 12 600 ₸" in det, det[:500])
    oid = mg.url.split("#order/")[1]

    # 4) флорист: в проверке только нужное, открытки нет
    fl = b.new_page(**p.devices["iPhone 13"]); fl.on("pageerror", lambda e: errs.append(str(e)))
    demo(fl, "florist"); fl.goto(BASE + f"/#work/{oid}"); fl.wait_for_selector(".big-time")
    if fl.locator("#ack").count():
        fl.click("#ack"); fl.wait_for_selector('[data-i="0"]:not([disabled])')
    labels = fl.locator(".chk span").all_inner_texts()
    check("флорист: 3 пункта (есть материалы), без открытки", len(labels) == 3 and not any("Открытка" in x for x in labels), labels)
    for i in range(len(labels)):
        fl.check(f'[data-i="{i}"]')
    fl.screenshot(path=f"{OUT}/florist_checks.png")
    fl.click("#done"); fl.wait_for_selector("#fcols")

    # 5) менеджер передаёт курьеру — подтверждает открытку
    mg.goto(BASE + f"/#order/{oid}"); mg.wait_for_selector('[data-act="delivery"]')
    mg.click('[data-act="delivery"]'); mg.wait_for_selector(".modal")
    check("перед доставкой спрашивает про открытку", "Открытка вложена?" in mg.inner_text(".modal h2") and "С юбилеем!" in mg.inner_text(".modal"))
    mg.locator(".modal button", has_text="Ещё нет").click(); mg.wait_for_timeout(500)
    check("«Ещё нет» — заказ остался «Собран»", "Собран" in mg.inner_text(".top h1"))
    mg.click('[data-act="delivery"]'); mg.wait_for_selector(".modal")
    mg.locator(".modal button", has_text="Да, открытка вложена").click()
    check("передан в доставку", wait_text(mg, ".toast", "Заказ передан в доставку"))
    check("в истории: «Открытка вложена»", wait_text(mg, ".tl", "Открытка вложена"))

    # 6) телефон: форма без горизонтальной прокрутки, строка состава читаема
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + "/#new"); ph.wait_for_selector("#form")
    ph.click("#line-add"); pick(ph, "#lines-box", "Розы красные", 5)
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth, document.querySelector('#lines-box [data-li=item]').getBoundingClientRect().width]")
    check("телефон: без горизонтальной прокрутки, название цветка во всю ширину", w[0] <= w[1] and w[2] > 250, w)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
