"""Несколько точек: директор новой студии добавляет вторую точку, привязывает флориста, заводит склад точки, создаёт заказ в точку,
переключает точки, смотрит сводку; флорист на телефоне видит только свою точку; касса просит выбрать точку.
Запуск: bash scripts/devserver.sh && python3 e2e/branches.py"""
import os
import sys
import time
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/branches")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def api(pg, method, path, body=None, token=None):
    return pg.evaluate("""async ([m, p, b, t]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + (t || localStorage.getItem('crm_token')),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body, token])


def login(pg, email):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login"); pg.wait_for_selector("#lf")
    pg.fill("#l-email", email); pg.fill("#l-pw", "password123"); pg.click("#lf button[type=submit]"); pg.wait_for_selector(".shell")


def wait_text(pg, sel, text, ms=10000):
    for _ in range(ms // 200):
        if text in pg.locator(sel).inner_text():
            return True
        pg.wait_for_timeout(200)
    return False


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    d = b.new_page(viewport={"width": 1366, "height": 900}); d.on("pageerror", lambda e: errs.append(str(e)))
    d.goto(BASE + "/#login")
    t = int(time.time())
    owner, fl_mail = f"own{t}@example.kz", f"fl{t}@example.kz"
    st, reg = api(d, "POST", "/auth/register", {"studio": "Студия с точками", "name": "Владелец", "email": owner, "password": "password123"}, "x").values()
    check("студия зарегистрирована", st == 201, reg)
    tok = reg["token"]
    api(d, "POST", "/stock", {"name": "Роза красная", "qty": 40, "min_qty": 5, "price": 900}, tok)
    fl = api(d, "POST", "/team", {"name": "Флорист Mega", "email": fl_mail, "password": "password123", "role": "florist"}, tok)["json"]["user"]
    login(d, owner)

    # одна точка: переключателя нет, на странице «Точки» — предложение добавить вторую
    check("одна точка: переключателя нет", d.locator("[data-br-pick]").count() == 0)
    d.goto(BASE + "/#branches"); d.wait_for_selector("#brf")
    check("«Точки»: объяснение для одной точки", "Добавьте вторую точку" in d.inner_text("#view"))
    d.fill("#br-main", "Абая, 10"); d.fill("#br-name", "ТРЦ Mega"); d.fill("#br-addr", "Розыбакиева, 247")
    d.click("#brf button[type=submit]"); d.wait_for_selector(".br-tbl")
    rows = d.locator(".br-tbl tbody tr").all_inner_texts()
    check("сводка: две точки", len(rows) == 2 and rows[0].startswith("Абая, 10") and "ТРЦ Mega" in rows[1], rows)
    check("переключатель точки появился в меню", d.locator(".side [data-br-pick]").count() == 1)
    br = api(d, "GET", "/branches")["json"]["branches"]; main, mega = br[0]["id"], br[1]["id"]

    # склад точки Mega
    d.select_option(".side [data-br-pick]", mega); d.goto(BASE + "/#stock"); d.wait_for_selector("#addItem")
    check("склад Mega пуст, а основной точки — нет", d.locator("text=Роза красная").count() == 0)
    d.click("#addItem"); d.wait_for_selector("#nm")
    check("новая позиция: выбрана точка Mega", d.eval_on_selector("#nbr", "s => s.value") == mega)
    d.fill("#nm", "Роза красная"); d.fill("#nq", "25"); d.fill("#np", "1000"); d.click("#m-actions button.pri")
    d.wait_for_selector("text=Роза красная")
    check("та же позиция на складе второй точки", any(i["branch_id"] == mega for i in api(d, "GET", f"/stock?branch={mega}")["json"]["items"]))

    # команда: флорист — в Mega
    d.goto(BASE + "/#team"); d.wait_for_selector(f'[data-setbr="{fl["id"]}"]')
    d.select_option(f'[data-setbr="{fl["id"]}"]', mega)
    check("флорист привязан к Mega", wait_text(d, "#toast-root, body", "видит только точку"))

    # новый заказ в точку Mega: склад формы — склад Mega
    d.goto(BASE + "/#new"); d.wait_for_selector("#f-branch")
    check("форма: точка заказа = выбранная в меню", d.eval_on_selector("#f-branch", "s => s.value") == mega)
    o_mega = api(d, "POST", "/orders", {"name": "Айгерим", "phone": "+77011112233", "addr": "Абая 1", "due_date": api(d, "GET", "/config")["json"]["today"],
                                        "due_time": "18:00", "items": "", "lines": [{"item_id": next(i["id"] for i in api(d, "GET", f"/stock?branch={mega}")["json"]["items"]), "qty": 3}],
                                        "price": 3000, "branch_id": mega, "send": True})["json"]["order"]
    o_main = api(d, "POST", "/orders", {"name": "Бакыт", "phone": "+77012223344", "addr": "Абая 2", "due_date": o_mega["due_date"],
                                        "due_time": "19:00", "items": "Букет на выбор", "price": 5000, "send": True})["json"]["order"]
    check("заказ без точки ушёл в основную", o_main["branch_id"] == main)

    # доска: Mega — только её заказ, «Все точки» — оба с меткой точки
    d.goto(BASE + "/#board"); d.wait_for_selector(".oc")
    check("доска Mega: только заказ Mega", d.locator(".oc").count() == 1 and "Айгерим" in d.inner_text(".oc"))
    d.select_option(".side [data-br-pick]", "")
    for _ in range(50):
        if d.locator(".oc").count() == 2:
            break
        d.wait_for_timeout(200)
    check("все точки: два заказа с меткой точки", d.locator(".oc").count() == 2 and d.locator(".oc .b-br").count() == 2)
    d.screenshot(path=f"{OUT}/board_all.png")

    # карточка заказа: точка и перенос
    d.goto(BASE + f"/#order/{o_main['id']}"); d.wait_for_selector(".br-line")
    check("карточка: видна точка", "Абая, 10" in d.inner_text(".br-line"))

    # касса: при «Все точки» сверка просит выбрать точку
    d.goto(BASE + "/#cash"); d.wait_for_selector("text=У каждой точки своя касса")
    check("касса: без точки сверки нет", d.locator("#c-save").count() == 0)
    d.select_option(".side [data-br-pick]", mega); d.wait_for_selector("#c-save")
    check("касса: в точке есть сверка", d.locator("#c-save").count() == 1)

    # сводка
    d.goto(BASE + "/#branches"); d.wait_for_selector(".br-tbl")
    t1 = d.locator(".br-tbl tbody tr").all_inner_texts()
    check("сводка: по одному заказу в точке и сотрудник в Mega", "1" in t1[0] and "ТРЦ Mega" in t1[1] and "3\u00a0000" in t1[1] and t1[1].split("\t")[-2] == "1", t1)
    d.screenshot(path=f"{OUT}/summary.png", full_page=True)
    w = d.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check("сводка без горизонтальной прокрутки", w[0] <= w[1], w)

    # роли и права
    d.goto(BASE + "/#roles"); d.wait_for_selector(".rights")
    check("права: строка про точки", "Точки: добавлять" in d.inner_text(".rights"))

    # флорист на телефоне: только Mega
    f = b.new_page(**p.devices["iPhone 13"]); f.on("pageerror", lambda e: errs.append(str(e)))
    login(f, fl_mail); f.wait_for_selector(".mobbar .br-pick.fixed")
    check("флорист: на телефоне видна его точка", "ТРЦ Mega" in f.inner_text(".mobbar .br-pick"))
    wait_text(f, "#view", f"№{o_mega['number']}")
    body = f.inner_text("#view")
    q = {o["id"] for o in api(f, "GET", f"/orders?date=all&branch={main}")["json"]["orders"]}
    check("флорист: только заказ своей точки", f"№{o_mega['number']}" in body and f"№{o_main['number']}" not in body and q == {o_mega["id"]}, (body[:200], q))
    check("флорист: чужой заказ закрыт", api(f, "GET", f"/orders/{o_main['id']}")["status"] == 404)
    w = f.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check("флорист: без горизонтальной прокрутки", w[0] <= w[1], w)
    f.screenshot(path=f"{OUT}/florist.png")

    # мобильный директор: переключатель в шапке
    m = b.new_page(**p.devices["iPhone 13"]); m.on("pageerror", lambda e: errs.append(str(e)))
    login(m, owner)
    bb = m.locator(".mobbar [data-br-pick]").bounding_box()
    check("телефон директора: переключатель в шапке ≥ 40 px", bb and bb["height"] >= 40, bb)
    w = m.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check("телефон директора: без горизонтальной прокрутки", w[0] <= w[1], w)
    m.screenshot(path=f"{OUT}/mobile_director.png")
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
