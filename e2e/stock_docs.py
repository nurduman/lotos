"""Этап 3 (PRD-1, PRD-2): накладная с закупочной и продажной ценой и сверкой итога, акт списания,
резерв и «свободно» на складе и в форме заказа, настройка «минус по складу».
Запуск: bash scripts/devserver.sh && python3 e2e/stock_docs.py"""
import os
import re
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/stock_docs")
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


def wait_text(pg, sel, text, ms=5000):
    for _ in range(ms // 100):
        if pg.locator(sel).count() and text in norm(pg.locator(sel).first.inner_text()):
            return True
        pg.wait_for_timeout(100)
    return False


def stock(pg):
    return {i["name"]: i for i in api(pg, "GET", "/stock")["json"]["items"]}


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errors = []
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
    mg = ctx.new_page(); mg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    demo(mg, "manager")

    # 1) накладная: пришло, закупка, сумма строки, продажная цена серым
    before = stock(mg)
    rose, tul = before["Розы красные"], before["Тюльпаны"]
    mg.goto(BASE + "/#stock"); mg.wait_for_selector(".stock-h")
    check("на складе есть «Акт списания» и «Приход по накладной»", mg.locator("a[href='#writeoff']").count() == 1 and mg.locator("a[href='#receive']").count() == 1)
    mg.click("a[href='#receive']"); mg.wait_for_selector("[data-q]")
    r = lambda name, col: mg.locator(".rcv-row", has_text=name).locator(f"[data-{col}]")
    check("продажная цена показана серым (подсказкой), поле пустое",
          r("Розы красные", "p").get_attribute("placeholder") == str(rose["price"]) and r("Розы красные", "p").input_value() == "")
    r("Розы красные", "q").fill("100"); r("Розы красные", "c").fill("450")
    check("сумма строки считается сама", norm(mg.locator(".rcv-row", has_text="Розы красные").locator("[data-s]").inner_text()) == "45 000 ₸",
          mg.locator(".rcv-row", has_text="Розы красные").locator("[data-s]").inner_text())
    r("Тюльпаны", "q").fill("50"); r("Тюльпаны", "c").fill("300"); r("Тюльпаны", "p").fill("700")
    check("изменённая продажная цена выделена", "chg" in (r("Тюльпаны", "p").get_attribute("class") or ""))
    check("итог по строкам в подвале", "итог 60 000 ₸" in norm(mg.inner_text("#rc-sum")), mg.inner_text("#rc-sum"))
    mg.fill("#rc-num", "E2E-17"); mg.fill("#rc-why", "Голландия"); mg.select_option("#rc-acc", "Kaspi")
    mg.fill("#rc-cost", "61000")
    check("расхождение с документом видно сразу", wait_text(mg, "#rc-sum", "расходится с документом на 1 000 ₸"), mg.inner_text("#rc-sum"))
    mg.screenshot(path=f"{OUT}/receive_diff.png", full_page=True)
    mg.click("#rc-save"); mg.wait_for_selector(".modal")
    check("перед проведением спрашивает про расхождение", "Сумма не совпадает" in mg.inner_text(".modal"))
    mg.click(".modal >> text=Проверить строки"); mg.wait_for_timeout(300)
    check("«Проверить строки» — ничего не проведено", stock(mg)["Розы красные"]["qty"] == rose["qty"])
    mg.fill("#rc-cost", "60000")
    check("совпало с документом", wait_text(mg, "#rc-sum", "совпадает с документом"))
    mg.click("#rc-save"); mg.wait_for_selector(".stock-h")
    check("накладная проведена с итогом", wait_text(mg, ".toast", "Приход проведён: 2 позиции на 60 000 ₸"), mg.inner_text("body")[:200])
    after = stock(mg)
    check("остатки, закупка и новая цена сохранены",
          (after["Розы красные"]["qty"], after["Розы красные"]["last_cost"], after["Розы красные"]["price"], after["Тюльпаны"]["price"])
          == (rose["qty"] + 100, 450, rose["price"], 700), (after["Розы красные"], after["Тюльпаны"]))
    check("закупка видна в строке склада", "закупка 450 ₸" in norm(mg.inner_text("#list")))
    mg.click("#docsBox summary"); mg.wait_for_selector("#docs .list-row")
    d = norm(mg.inner_text("#docs"))
    check("журнал накладных: номер, поставщик, оплата, сумма", "Накладная №E2E-17 · Голландия" in d and "Kaspi" in d and "60 000 ₸" in d, d[:200])

    # 2) резерв: заказ с цветами без сборки — «в резерве» и «свободно»
    ln = [{"item_id": after["Пионы розовые" if "Пионы розовые" in after else "Тюльпаны"]["id"], "qty": 7}]
    tid = ln[0]["item_id"]; name = next(n for n, i in after.items() if i["id"] == tid)
    o = api(mg, "POST", "/orders", {"name": "Резерв E2E", "phone": "+77015550101", "addr": "ул. Абая 1", "due_date": mg.evaluate("S.today"),
                                     "due_time": "18:00", "channel": "WhatsApp", "items": "", "lines": ln, "price": 9000})
    check("заказ с составом создан", o["status"] == 201, o)
    it = stock(mg)[name]
    check("в API: резерв и свободно", it["reserved"] >= 7 and it["free"] == it["qty"] - it["reserved"], it)
    mg.goto(BASE + "/#board"); mg.goto(BASE + "/#stock"); mg.wait_for_selector(".stock-h")
    rowtxt = norm(mg.locator(".list-row", has_text=name).first.inner_text())
    check("на складе: «в резерве N · свободно M»", f"в резерве {it['reserved']} · свободно {it['free']}" in rowtxt, rowtxt)
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#form")
    mg.click("#line-add"); mg.locator("#lines-box [data-li=item]").last.fill(name.split()[0])
    mg.wait_for_selector(".pick-list:not(.hide) [role=option]")
    opt = norm(mg.locator(".pick-list:not(.hide) [role=option]", has_text=name).first.inner_text())
    check("в форме заказа подсказка «свободно N из M»", f"свободно {it['free']} из {it['qty']}" in opt, opt)
    mg.locator(".pick-list:not(.hide) [role=option]", has_text=name).first.click()
    mg.locator("#lines-box [data-li=qty]").last.fill(str(it["free"] + 3))
    w = norm(mg.locator("#lines-box .line-warn").first.inner_text()) if mg.locator("#lines-box .line-warn").count() else ""
    check("больше свободного — предупреждение, не запрет", "Свободно только" in w and "Сохранить можно" in w, w)

    # 3) телефон: накладная карточками без прокрутки вбок
    ph = br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ru-RU").new_page()
    ph.on("console", lambda m: m.type == "error" and errors.append(m.text))
    demo(ph, "manager"); ph.goto(BASE + "/#receive"); ph.wait_for_selector("[data-q]")
    over = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: накладная без прокрутки вбок", over <= 0, over)
    lab = ph.evaluate("getComputedStyle(document.querySelector('.rcv-row:not(.rcv-th) .rcv-c'), '::before').content")
    check("телефон: у полей строки видны подписи", "Пришло" in lab, lab)
    hgt = ph.evaluate("document.querySelector('.rcv-row:not(.rcv-th) [data-q]').getBoundingClientRect().height")
    check("телефон: поле не ниже 40 px", hgt >= 40, hgt)
    ph.screenshot(path=f"{OUT}/receive_phone.png", full_page=False)

    # 4) флорист: акт списания на несколько позиций, всё или ничего
    fl = ctx.new_page(); fl.on("console", lambda m: m.type == "error" and errors.append(m.text))
    demo(fl, "florist"); fl.goto(BASE + "/#stock"); fl.wait_for_selector(".stock-h")
    check("флорист: есть «Акт списания», нет прихода", fl.locator("a[href='#writeoff']").count() == 1 and fl.locator("a[href='#receive']").count() == 0)
    check("флорист: цен и закупки не видно", "₸" not in fl.inner_text("#list"))
    fl.click("a[href='#writeoff']"); fl.wait_for_selector("[data-q]")
    s0 = stock(fl)
    wr = lambda name: fl.locator(".wo-row", has_text=name).locator("[data-q]")
    wr("Розы красные").fill(str(s0["Розы красные"]["qty"] + 1))
    check("больше остатка — строка красная, провести нельзя",
          "err" in fl.locator(".wo-row", has_text="Розы красные").get_attribute("class") and fl.locator("#wo-save").is_disabled())
    wr("Розы красные").fill("5"); wr("Тюльпаны").fill("3")
    fl.click(".chip:has-text('Брак поставщика')"); fl.fill("#wo-note", "e2e")
    check("счётчик позиций в акте", "Позиций в акте: 2" in fl.inner_text("#wo-sum") and not fl.locator("#wo-save").is_disabled())
    fl.screenshot(path=f"{OUT}/writeoff.png", full_page=True)
    fl.click("#wo-save"); fl.wait_for_selector(".stock-h")
    check("акт проведён", wait_text(fl, ".toast", "Списано: 2 позиции"))
    s1 = stock(fl)
    check("остатки уменьшились", (s1["Розы красные"]["qty"], s1["Тюльпаны"]["qty"]) == (s0["Розы красные"]["qty"] - 5, s0["Тюльпаны"]["qty"] - 3))
    mv = [m for m in api(fl, "GET", "/stock/moves")["json"]["moves"] if m["reason"] == "Акт списания: Брак поставщика (e2e)"]
    check("в истории — две строки акта", len(mv) == 2, mv)
    check("флорист не открывает журнал накладных", api(fl, "GET", "/stock/docs")["status"] == 403)

    # 5) директор: настройка «минус по складу» (в общей демо-студии закрыта — видно понятное сообщение)
    dr = ctx.new_page(); dr.on("console", lambda m: m.type == "error" and errors.append(m.text))
    demo(dr, "director"); dr.goto(BASE + "/#stock"); dr.wait_for_selector(".stock-h")
    check("директор видит настройку, выключена по умолчанию", dr.locator("#negOk").count() == 1 and not dr.is_checked("#negOk"))
    dr.click("#negOk")
    check("в демо-студии менять нельзя — сообщение и галочка вернулась", wait_text(dr, ".toast", "В демо-студии нельзя") and not dr.is_checked("#negOk"))
    check("менеджер не видит настройку", mg.locator("#negOk").count() == 0)

    check("нет ошибок в консоли", not [e for e in errors if "403" not in e and "Failed to load resource" not in e], errors)
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
