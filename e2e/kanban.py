"""Доски: перетаскивание карточек менеджером (мышь и палец), канбан флориста, подсветка неоплаченных, этапы заказа.
Запуск: bash scripts/devserver.sh && python3 e2e/kanban.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/kanban")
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


def col_of(pg, num):
    return pg.evaluate("n => [...document.querySelectorAll('.col[data-s]')].find(c => [...c.querySelectorAll('.oc .num')].some(x => x.textContent === '№' + n))?.dataset.s || null", num)


def card(pg, num):
    return pg.locator(".cols .oc", has=pg.locator(".num", has_text=f"№{num}"))


def mouse_drag(pg, num, to):
    b = card(pg, num).bounding_box(); t = pg.locator(f".col[data-s={to}]").bounding_box()
    pg.mouse.move(b["x"] + 30, b["y"] + 20); pg.mouse.down()
    for i in range(1, 11):
        pg.mouse.move(b["x"] + 30 + (t["x"] + 60 - b["x"] - 30) * i / 10, b["y"] + 20 + (t["y"] + 80 - b["y"] - 20) * i / 10)
        pg.wait_for_timeout(16)
    return lambda: pg.mouse.up()


def wait_col(pg, num, s, ms=8000):
    for _ in range(ms // 200):
        if col_of(pg, num) == s:
            return True
        pg.wait_for_timeout(200)
    return False


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1500, "height": 950})
    mg.on("pageerror", lambda e: errs.append(str(e)))
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "409" not in m.text else None)
    demo(mg, "manager"); mg.wait_for_selector("#cols .oc")
    check("подсказка про перетаскивание", "можно перетащить" in mg.inner_text(".dnd-hint"))
    # 0) неоплаченные подсвечены красным, фильтр «Не оплачено»
    info = mg.evaluate("""() => [...document.querySelectorAll('.cols .oc')].map(c => ({n: c.querySelector('.num').textContent, debt: c.classList.contains('debt'), hot: c.classList.contains('hot'), stripe: getComputedStyle(c).borderLeftWidth, badge: [...c.querySelectorAll('.badge')].map(b => b.textContent).join('|')}))""")
    bad = [i for i in info if ("Не оплачено" in i["badge"] or "Предоплата" in i["badge"]) != i["debt"]]
    check("неоплаченные карточки — с красной полосой, оплаченные — без", any(i["debt"] for i in info) and not bad and all(i["stripe"] == "4px" for i in info if i["debt"]), bad or info)
    check("в карточке видно, сколько получить", all("₸" in i["badge"] for i in info if i["debt"]), [i["badge"] for i in info if i["debt"]])
    n_debt = sum(i["debt"] for i in info)
    check("в шапке — сколько не оплачено и на какую сумму", f"не оплачено {n_debt} на" in norm(mg.inner_text(".top .sub")), mg.inner_text(".top .sub"))
    mg.click("label.chip-debt"); mg.wait_for_timeout(300)
    left = mg.evaluate("[...document.querySelectorAll('.cols .oc')].every(c => c.classList.contains('debt')) && document.querySelectorAll('.cols .oc').length")
    check("фильтр «Не оплачено» оставляет только должников", left == n_debt, left)
    mg.screenshot(path=f"{OUT}/unpaid_filter.png")
    mg.click("label.chip-debt"); mg.wait_for_timeout(300)
    # 1) «Принят» → «Сборка» = отправить флористу
    up = mouse_drag(mg, 1003, "assembling")
    hl = mg.evaluate("[...document.querySelectorAll('.col[data-s]')].map(c => c.dataset.s + ':' + (c.classList.contains('drop-ok') ? 'ok' : c.classList.contains('drop-no') ? 'no' : 'home')).join(' ')")
    check("во время перетаскивания подсвечены разрешённые колонки", hl == "new:home assembling:ok ready:ok delivery:no done:no", hl)
    mg.screenshot(path=f"{OUT}/drag_desktop.png")
    up()
    check("мышь: «Принят» → «Сборка» отправляет флористу", wait_text(mg, ".toast", "№1003 отправлен флористу") and wait_col(mg, 1003, "assembling"))
    # 2) запрещённый переход объясняется, карточка остаётся
    mouse_drag(mg, 1005, "ready")()
    check("«Сборка» → «Собран»: менеджер отмечает сам", wait_text(mg, ".toast", "букет собран") and wait_col(mg, 1005, "ready"))
    # 3) «Выполнен» — с подтверждением; Esc — отмена
    mouse_drag(mg, 1007, "done")()
    mg.wait_for_selector(".modal")
    h2 = mg.inner_text(".modal h2")
    check("«Выполнен» спрашивает подтверждение или доплату", "выполнен?" in h2 or "оплачен не полностью" in h2, h2)
    mg.keyboard.press("Escape"); mg.wait_for_timeout(600)
    check("Esc — заказ остался в «Доставке»", col_of(mg, 1007) == "delivery")
    mouse_drag(mg, 1006, "done")(); mg.wait_for_selector(".modal")
    mg.locator("#m-actions .pri").click()
    check("подтвердили — заказ выполнен", wait_col(mg, 1006, "done"))
    # 4) обычный клик по карточке по-прежнему открывает заказ
    card(mg, 1004).click(); mg.wait_for_selector("#ofocus")
    check("клик без перетаскивания открывает заказ", "#order/" in mg.url, mg.url)
    steps = lambda: mg.evaluate("[...document.querySelectorAll('.steps li')].map(l => l.dataset.step + ':' + l.className)")
    check("этапы: новый заказ — шаг «Принят» текущий", steps()[:2] == ["new:now", "assembling:next"], steps())
    check("этапы: подсказка что дальше", "Дальше: отправить флористу" in mg.inner_text(".steps"))
    mg.goto(BASE + "/#board"); mg.wait_for_selector("#cols .oc"); card(mg, 1006).click(); mg.wait_for_selector(".steps")
    st = steps()
    check("этапы: выполненный заказ — все шаги пройдены, со временем", all(x.endswith(":past") for x in st) and mg.locator(".steps li.past .st").first.inner_text().strip() != "", st)
    mg.goto(BASE + "/#board"); mg.wait_for_selector("#cols .oc"); card(mg, 1003).click(); mg.wait_for_selector(".steps")
    check("этапы: самовывоз — без шага «В доставке», последний «Выдан»", "delivery" not in str(steps()) and "Выдан" in mg.inner_text(".steps"), mg.inner_text(".steps"))
    check("этапы: отправленный — время отправки флористу", steps()[1] == "assembling:now" and mg.locator(".steps li.now .st").inner_text().strip() != "", steps())
    mg.screenshot(path=f"{OUT}/steps.png", clip={"x": 230, "y": 0, "width": 1270, "height": 330})
    # 5) телефон: удержание и перетаскивание пальцем
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.wait_for_selector("#cols .oc")
    cdp = ph.context.new_cdp_session(ph)
    card(ph, 1004).scroll_into_view_if_needed(); ph.evaluate("scrollBy(0, 150)"); ph.wait_for_timeout(200)
    bb = card(ph, 1004).bounding_box(); x, y = bb["x"] + 40, bb["y"] + 30
    touch = lambda kind, px, py: cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if kind == "touchEnd" else [{"x": px, "y": py}]})
    # короткий свайп — это прокрутка, не перетаскивание
    touch("touchStart", x, y); [touch("touchMove", x + 20 * i, y) for i in range(1, 6)]; touch("touchEnd", 0, 0); ph.wait_for_timeout(500)
    check("телефон: быстрый свайп не переносит карточку", col_of(ph, 1004) == "new")
    tb = ph.locator(".col[data-s=assembling]").bounding_box()
    touch("touchStart", x, y); ph.wait_for_timeout(450)
    tx, ty = tb["x"] + 30, tb["y"] + 60
    for i in range(1, 13):
        touch("touchMove", x + (tx - x) * i / 12, y + (ty - y) * i / 12); ph.wait_for_timeout(20)
    touch("touchEnd", 0, 0)
    check("телефон: удержание и перенос — отправлен флористу", wait_text(ph, ".toast", "№1004 отправлен флористу") and wait_col(ph, 1004, "assembling"))
    # 6) канбан флориста: заказы 1003 и 1004 менеджер только что отправил — они в «Новые»
    fl = b.new_page(viewport={"width": 1400, "height": 900}); fl.on("pageerror", lambda e: errs.append(str(e)))
    demo(fl, "florist"); fl.wait_for_selector("#fcols .fcard")
    fcol = lambda pg, n: pg.evaluate("n => [...document.querySelectorAll('.fcol')].find(c => c.innerText.includes('№' + n))?.dataset.s || null", n)
    heads = fl.locator(".fcol > h3").all_inner_texts()
    check("флорист: колонки «Новые / Собираю / Собран»", [h.split()[0].lower() for h in heads] == ["новые", "собираю", "собран"], heads)
    check("флорист: отправленный заказ — в «Новые»", fcol(fl, 1003) == "new", fcol(fl, 1003))
    def fdrag(pg, n, to):
        bb = pg.locator(".fcard", has_text=f"№{n}").bounding_box(); t = pg.locator(f".fcol[data-s={to}]").bounding_box()
        pg.mouse.move(bb["x"] + 30, bb["y"] + 20); pg.mouse.down()
        for i in range(1, 11):
            pg.mouse.move(bb["x"] + 30 + (t["x"] + 60 - bb["x"] - 30) * i / 10, bb["y"] + 20 + (t["y"] + 80 - bb["y"] - 20) * i / 10); pg.wait_for_timeout(16)
        pg.mouse.up()
    fdrag(fl, 1003, "work")
    ok = wait_text(fl, ".toast", "№1003: принят в работу")
    for _ in range(30):
        if fcol(fl, 1003) == "work": break
        fl.wait_for_timeout(200)
    check("флорист: перетащил в «Собираю» — заказ принят", ok and fcol(fl, 1003) == "work", fcol(fl, 1003))
    fdrag(fl, 1004, "ready")
    check("флорист: из «Новые» сразу в «Собран» нельзя", wait_text(fl, ".toast", "Сначала примите заказ") and fcol(fl, 1004) == "new")
    fl.screenshot(path=f"{OUT}/florist_desktop.png")
    fdrag(fl, 1003, "ready"); fl.wait_for_selector(".big-time")
    check("флорист: в «Собран» — открывается проверка 4 из 4", "#work/" in fl.url and "Отмечено 0 из" in fl.inner_text("#view"))
    fp = b.new_page(**p.devices["iPhone 13"]); fp.on("pageerror", lambda e: errs.append(str(e)))
    demo(fp, "florist"); fp.wait_for_selector("#fcols .fcard")
    w = fp.evaluate("[document.getElementById('fcols').scrollWidth, document.getElementById('fcols').clientWidth, document.documentElement.scrollWidth, innerWidth]")
    check("флорист, телефон: колонки листаются вбок, страница не шире экрана", w[0] > w[1] and w[2] <= w[3], w)
    fp.locator("#tabs [data-t=ready]").click(); fp.wait_for_timeout(700)
    x = fp.evaluate("(r => [r.left, r.right, innerWidth])(document.getElementById('fc-ready').getBoundingClientRect())")
    check("флорист, телефон: кнопка «Собран» листает к колонке", x[0] >= 0 and x[1] <= x[2] + 1, x)
    fp.screenshot(path=f"{OUT}/florist_phone.png")
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
