"""Этап 4 (PRD-3, без себестоимости): справочник услуг у директора, услуги в заказе кнопкой,
сумма услуг входит в расчётную цену, цена фиксируется при сохранении, флорист видит услуги без цен.
Запуск: bash scripts/devserver.sh && python3 e2e/services.py"""
import os
import re
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/services")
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


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u00a0", " ").replace("\u202f", " "))


def wait_val(pg, sel, want, ms=4000):
    for _ in range(ms // 100):
        if pg.input_value(sel) == want:
            return True
        pg.wait_for_timeout(100)
    return False


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errs = []
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")

    # 1) директор ведёт справочник
    dr = ctx.new_page(); dr.on("pageerror", lambda e: errs.append(str(e)))
    demo(dr, "director"); dr.goto(BASE + "/#more"); dr.wait_for_selector("a[href='#services']")
    check("в «Ещё» у директора есть «Услуги и цены»", dr.locator("a[href='#services']").count() == 1)
    dr.click("a[href='#services']"); dr.wait_for_selector(".svc-row")
    names = dr.evaluate("[...document.querySelectorAll('.svc-row [data-k=name]')].map(i => i.value)")
    check("в демо есть услуги", "Оформление" in names, names)
    dr.click("#sv-add"); dr.wait_for_timeout(300)
    check("пустое название — ошибка у поля", "название" in dr.inner_text("#sv-err").lower(), dr.inner_text("#sv-err"))
    dr.fill("#sv-n", "Букет в коробке"); dr.fill("#sv-p", "2500"); dr.press("#sv-p", "Enter")
    dr.wait_for_selector(".svc-row [data-k=name] >> nth=3")
    check("услуга добавлена Enter-ом", "Букет в коробке" in dr.evaluate("[...document.querySelectorAll('.svc-row [data-k=name]')].map(i => i.value)"))
    row = dr.locator(".svc-row", has=dr.locator("[data-k=name][value='Доставка за город']"))
    row.locator("[data-k=active]").uncheck(); dr.wait_for_timeout(500)
    svc = {x["name"]: x for x in api(dr, "GET", "/services")["json"]["services"]}
    check("выключенная услуга сохранена", svc["Доставка за город"]["active"] is False)
    dr.screenshot(path=f"{OUT}/directory.png", full_page=True)

    # 2) менеджер: услуги кнопкой, расчётная цена
    mg = ctx.new_page(); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager"); mg.goto(BASE + "/#new"); mg.wait_for_selector("#svc-add .chip")
    chips = norm(mg.inner_text("#svc-add"))
    check("кнопки услуг с ценой, выключенной нет", "+ Оформление 1 500 ₸" in chips and "Доставка за город" not in chips, chips)
    check("менеджер не видит ссылки на справочник", mg.locator("#svc-add a[href='#services']").count() == 0)
    mg.click("#line-add"); mg.locator("#lines-box [data-li=item]").last.type("пион"); mg.keyboard.press("Enter"); mg.keyboard.type("10")
    check("цветы: 25 000", wait_val(mg, "#f-price", "25000"), mg.input_value("#f-price"))
    mg.click("#svc-add [data-sadd] >> text=Оформление")
    check("услуга добавлена строкой, фокус на количестве", mg.locator(".svc-line").count() == 1 and mg.evaluate("document.activeElement.dataset.sv") == "qty")
    mg.keyboard.type("2")
    check("сумма строки 3 000", norm(mg.locator(".svc-line .line-sum").inner_text()) == "3 000 ₸", mg.locator(".svc-line .line-sum").inner_text())
    check("цена = цветы + услуги = 28 000", wait_val(mg, "#f-price", "28000"), mg.input_value("#f-price"))
    check("подсказка показывает услуги", "услуги 3 000 ₸" in norm(mg.inner_text("#price-hint")), mg.inner_text("#price-hint"))
    check("добавленной услуги нет среди кнопок", "Оформление" not in mg.inner_text("#svc-add"))
    mg.click('[data-pack="1500"]')
    check("+ упаковка = 29 500", wait_val(mg, "#f-price", "29500"), mg.input_value("#f-price"))
    mg.fill("#f-services", "ленту в цвет")
    mg.screenshot(path=f"{OUT}/form.png")
    mg.fill("#f-name", "Услуги E2E"); mg.fill("#f-phone", "+77015550077")
    mg.click('[data-day="1"]'); mg.fill("#f-due_time", "16:00"); mg.fill("#ap-street", "ул. Цветочная"); mg.fill("#ap-house", "9")
    mg.wait_for_timeout(300); mg.click("#save")
    for _ in range(60):
        if "#order/" in mg.url:
            break
        if mg.locator(".modal button", has_text="Это другой заказ").count():
            mg.locator(".modal button", has_text="Это другой заказ").first.click()
        mg.wait_for_timeout(200)
    check("заказ сохранён", "#order/" in mg.url, mg.url)
    oid = mg.url.split("#order/")[1]
    o = api(mg, "GET", f"/orders/{oid}")["json"]["order"]
    check("в заказе: услуга, цена 29 500 = расчётной", [(x["name"], x["qty"], x["price"]) for x in o["svc"]] == [("Оформление", 2, 1500)]
          and o["price"] == 29500 and o["calc_price"] == 29500 and o["services"] == "ленту в цвет", o)
    mg.wait_for_selector("dt")
    card = norm(mg.inner_text("#view"))
    check("карточка: услуги с суммой и комментарий", "Оформление × 2" in card and "3 000 ₸" in card and "ленту в цвет" in card, card[:400])

    # 3) справочник подорожал — в заказе цена прежняя, правка количества тоже по старой цене
    sid = svc["Оформление"]["id"]
    api(dr, "PATCH", f"/services/{sid}", {"price": 2000})
    mg.reload(); mg.wait_for_selector('[data-act="edit"]'); mg.click('[data-act="edit"]'); mg.wait_for_selector(".svc-line")
    mg.wait_for_timeout(500)
    check("правка: цена осталась 29 500 (расчётная)", mg.input_value("#f-price") == "29500" and mg.locator("#price-change").count() == 1, mg.input_value("#f-price"))
    mg.locator(".svc-line [data-sv=qty]").fill("3")
    check("правка: +1 оформление по старой цене → 31 000", wait_val(mg, "#f-price", "31000"), mg.input_value("#f-price"))
    api(dr, "PATCH", f"/services/{sid}", {"price": 1500})

    # 4) флорист видит услуги без цен
    fl = ctx.new_page(); fl.on("pageerror", lambda e: errs.append(str(e)))
    api(mg, "POST", f"/orders/{oid}/send", {})
    demo(fl, "florist")
    fo = api(fl, "GET", f"/orders/{oid}")["json"]["order"]
    check("флорист: услуги без цен", fo["svc"] == [{"name": "Оформление", "qty": 2}] and "calc_price" not in fo, fo.get("svc"))
    check("флорист: услуга — пункт проверки", "Услуги выполнены: Оформление × 2" in fo["checks"], fo["checks"])
    check("флорист: справочник закрыт", api(fl, "GET", "/services")["status"] == 403)

    # 5) телефон: строки услуг и кнопки
    ph = br.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + "/#new"); ph.wait_for_selector("#svc-add .chip")
    hs = ph.evaluate("[...document.querySelectorAll('#svc-add .chip')].map(e => e.getBoundingClientRect().height)")
    check("телефон: кнопки услуг не меньше 36 px", min(hs) >= 36, hs)
    ph.locator("#svc-add .chip").first.tap()
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("телефон: без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.screenshot(path=f"{OUT}/phone_form.png", full_page=True)
    check("нет ошибок на странице", not errs, errs[:3])
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
