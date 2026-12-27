"""Этап 5: возврат заказа из «Выполнен» (PRD-5), подбор клиентов и «год назад заказывал(а)» (PRD-4), «Настройки студии».
Запуск: bash scripts/devserver.sh && python3 e2e/repeat_reopen.py"""
import os
import re
import sys
import uuid
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from conftest import pg  # noqa: E402  — сдвиг даты заказа на год назад прямо в тестовой БД

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/repeat_reopen")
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


def owner(sql):
    r = pg(["-U", "crm_owner", "-d", "crm_test", "-At", "-c", sql])
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def done_order(p_, name, phone, price, **extra):
    t = date.fromisoformat(api(p_, "GET", "/config")["json"]["today"])
    body = {"name": name, "phone": phone, "addr": "ул. Абая 10", "due_date": t.isoformat(), "due_time": "12:00", "channel": "WhatsApp",
            "items": "Розы 25", "price": price, "paid": price, "confirm_duplicate": True, **extra}
    r = api(p_, "POST", "/orders", body); assert r["status"] == 201, r
    o = r["json"]["order"]
    api(p_, "POST", f"/orders/{o['id']}/status", {"status": "ready"})
    r = api(p_, "POST", f"/orders/{o['id']}/status", {"status": "done"}); assert r["status"] == 200, r
    return r["json"]["order"], t


def norm(s):
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ").replace("\u202f", " "))


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errs = []
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")

    # 1) «год назад заказывал(а)»
    mg = ctx.new_page(); mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")
    a, t = done_order(mg, "Годовщина Тест", "+77019990011", 15000, recipient_name="Мама", recipient_phone="+77019990012")
    owner(f"UPDATE orders SET due_date = '{(t.replace(year=t.year - 1) + timedelta(days=1)).isoformat()}' WHERE id = '{a['id']}'")
    mg.goto(BASE + "/#board"); mg.wait_for_selector(".rem.anniv")
    row = mg.locator(f".rem.anniv[data-aid='{a['id']}']")
    txt = norm(row.inner_text())
    check("доска: «завтра · год с заказа №…» с получателем", f"год с заказа №{a['number']}" in txt and "завтра" in txt and "Мама" in txt, txt)
    href = row.locator("a.btn", has_text="WhatsApp").get_attribute("href")
    check("WhatsApp с заготовкой про прошлый год", "wa.me/77019990011" in href and "%D0%93%D0%BE%D0%B4%20%D0%BD%D0%B0%D0%B7%D0%B0%D0%B4" in href, href)
    row.locator("[data-arep]").click(); mg.wait_for_selector("#f-name")
    mg.wait_for_timeout(300)
    check("«Повторить заказ»: заказчик и дата годовщины", mg.input_value("#f-name") == "Годовщина Тест" and mg.input_value("#f-due_date") == (t + timedelta(days=1)).isoformat(),
          (mg.input_value("#f-name"), mg.input_value("#f-due_date")))
    mg.goto(BASE + "/#clients"); mg.wait_for_selector(".rem.anniv")
    mg.locator(f".rem.anniv[data-aid='{a['id']}'] [data-ahide]").click()
    mg.wait_for_timeout(800)
    check("«Скрыть» убирает напоминание", mg.locator(f".rem.anniv[data-aid='{a['id']}']").count() == 0)

    # 2) подбор клиентов
    mg.click("#cf summary")
    big, _ = done_order(mg, "Крупный Клиент", "+77019990021", 120000)
    mg.click("[data-pre=big]"); mg.wait_for_selector(".cf-row")
    rows = mg.locator(".cf-row")
    names = [norm(rows.nth(i).locator("b").first.inner_text()) for i in range(rows.count())]
    want = api(mg, "GET", f"/clients?sum_min=100000&from={(t.replace(year=t.year - 1) + timedelta(days=1)).isoformat()}&to={t.isoformat()}")["json"]["clients"]
    check("«100 000 ₸ и больше за год» — как на сервере", names == [c["name"] for c in want] and "Крупный Клиент" in names, (names[:5], [c["name"] for c in want][:5]))
    check("сумма и число заказов видны", "120 000 ₸" in norm(mg.locator(".cf-row", has_text="Крупный Клиент").inner_text()))
    wa = mg.locator(".cf-row", has_text="Крупный Клиент").locator("a.btn").get_attribute("href")
    check("WhatsApp по одному: имя подставлено", "wa.me/77019990021" in wa and "%D0%9A%D1%80%D1%83%D0%BF%D0%BD%D1%8B%D0%B9" in wa, wa)
    check("поиск по имени отключён, пока работает фильтр", mg.is_disabled("#q"))
    mg.fill("#cf-min", "сто"); mg.click("#cff button[type=submit]"); mg.wait_for_timeout(600)
    check("ошибка фильтра — у поля", "Целое число" in mg.inner_text('#cff [data-fld="sum_min"]'))
    mg.click("#cf-reset"); mg.wait_for_selector("a.list-row")
    check("«Сбросить» — обычный список", not mg.is_disabled("#q") and mg.locator(".cf-row").count() == 0)
    mg.screenshot(path=f"{OUT}/clients.png", full_page=True)

    # 3) менеджер не может вернуть из «Выполнен»
    mg.goto(BASE + f"/#order/{big['id']}"); mg.wait_for_selector(".reopen-hint")
    check("менеджер: подсказка «вернуть может только директор», кнопки нет", mg.locator("[data-act=reopen]").count() == 0)
    check("менеджер: API возврата — 403", api(mg, "POST", f"/orders/{big['id']}/reopen", {"status": "delivery", "reason": "x"})["status"] == 403)

    # 4) директор возвращает заказ
    dr = ctx.new_page(); dr.on("pageerror", lambda e: errs.append(str(e)))
    demo(dr, "director")
    bal0 = api(dr, "GET", f"/clients/{big['client_id']}/profile")["json"]["loyalty"]["bonus"]
    dr.goto(BASE + f"/#order/{big['id']}"); dr.wait_for_selector("[data-act=reopen]")
    dr.click("[data-act=reopen]"); dr.wait_for_selector("#ro-r")
    check("в окне: куда вернуть и что произойдёт с бонусами", "Бонусы" in dr.inner_text(".ro-what") and dr.locator("[data-seg=ro] [aria-pressed=true]").inner_text() == "Доставка")
    dr.locator(".modal button", has_text="Вернуть").last.click(); dr.wait_for_timeout(300)
    check("без причины — ошибка", "причину" in dr.inner_text("#ro-err"))
    dr.fill("#ro-r", "Отметили не тот заказ"); dr.locator(".modal button", has_text="Вернуть").last.click()
    dr.wait_for_selector(".reopen-mark")
    o = api(dr, "GET", f"/orders/{big['id']}")["json"]["order"]
    check("статус «Доставка», метка «возвращали»", o["status"] == "delivery" and o["reopened"] == 1 and "Доставка" in dr.inner_text("h1"))
    bal1 = api(dr, "GET", f"/clients/{big['client_id']}/profile")["json"]["loyalty"]["bonus"]
    check("бонусы за заказ списаны", bal0 - bal1 == big["bonus_accrued"] and big["bonus_accrued"] > 0, (bal0, bal1, big["bonus_accrued"]))
    red = dr.locator(".tl li.reopen")
    check("в истории красная метка с причиной", red.count() == 1 and "Отметили не тот заказ" in red.inner_text())
    dr.screenshot(path=f"{OUT}/reopened.png", full_page=True)
    dr.goto(BASE + "/#log"); dr.wait_for_selector("#logf"); dr.click("#logf [data-k=reopen]"); dr.wait_for_timeout(600)
    check("журнал: фильтр «Возвраты»", dr.locator(".tl li").count() >= 1 and all("Возвращён" in x for x in dr.locator(".tl li").all_inner_texts()))
    dr.evaluate("S.board.date = 'all'"); dr.goto(BASE + "/#board"); dr.wait_for_selector(f".oc[data-id='{big['id']}']")
    check("доска: метка «Был возвращён»", dr.locator(f".oc[data-id='{big['id']}'] .b-reopen").count() == 1)
    # повторное «Выполнен» — бонусы снова начислены один раз
    api(dr, "POST", f"/orders/{big['id']}/status", {"status": "done"})
    check("повторное «Выполнен» — бонусы как были", api(dr, "GET", f"/clients/{big['client_id']}/profile")["json"]["loyalty"]["bonus"] == bal0)

    # 5) «Настройки студии» и бонусы в «Клиентах»
    dr.goto(BASE + "/#more"); dr.wait_for_selector(".more-h")
    st = dr.locator(".more-h + .card").inner_text()
    check("«Ещё» → «Настройки студии»", all(x in st for x in ("Услуги и цены", "Бонусы и скидки", "Каналы и город", "Роли и права")), st)
    dr.goto(BASE + "/#channels"); dr.wait_for_selector("#chf, .chan-list")
    check("в «Каналах» правил бонусов больше нет", dr.locator("#cb").count() == 0)
    dr.goto(BASE + "/#clients"); dr.click("#loyBtn"); dr.wait_for_selector("#cb")
    check("«Клиенты» → «Бонусы и скидки»", dr.input_value("#cb") == "5")
    dr.keyboard.press("Escape")

    # 6) телефон
    ph = br.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + "/#clients"); ph.wait_for_selector("#cf")
    ph.locator("#cf summary").tap(); ph.locator("[data-pre=loyal]").tap(); ph.wait_for_timeout(1000)
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("телефон: подбор клиентов без горизонтальной прокрутки", w[0] <= w[1], w)
    hs = ph.evaluate("[...document.querySelectorAll('.cf-pre .chip, #cf summary')].map(e => e.getBoundingClientRect().height)")
    check("телефон: кнопки фильтра не меньше 36 px", min(hs) >= 36, hs)
    ph.screenshot(path=f"{OUT}/phone_clients.png", full_page=True)
    check("нет ошибок на странице", not errs, errs[:3])
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
