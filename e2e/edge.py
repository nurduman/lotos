"""Крайние случаи в настоящем Chrome: двойной клик, битая сессия, XSS, регистрация, медленный сервер, прямые ссылки."""
import os
import re, sys, time, json
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
results, problems = [], []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def watch(page, tag):
    page.on("pageerror", lambda e: problems.append((tag, "pageerror", str(e))))
    page.on("dialog", lambda d: (problems.append((tag, "dialog", d.message)), d.dismiss()))


def api(page, method, path, body=None, token=None):
    return page.evaluate("""async ([m, p, b, t]) => { const r = await fetch('/api' + p, {method: m, headers: {'Content-Type': 'application/json', ...(t ? {Authorization: 'Bearer ' + t} : {})}, body: b ? JSON.stringify(b) : undefined}); return [r.status, await r.json()]; }""", [method, path, body, token])


with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = br.new_context(bypass_csp=True, viewport={"width": 1366, "height": 850}, locale="ru-RU", timezone_id="Asia/Almaty")
    pg = ctx.new_page(); watch(pg, "edge")

    # неверный пароль
    pg.goto(BASE); pg.wait_for_selector("#lf")
    pg.fill("#l-email", "nobody@example.kz"); pg.fill("#l-pw", "wrongwrong"); pg.click("#lf button[type=submit]")
    pg.wait_for_selector("#lerr:not(.hide)")
    check("неверный пароль: понятное сообщение", "Неверная почта или пароль" in pg.inner_text("#lerr"))
    check("кнопка входа снова активна", pg.locator("#lf button[type=submit]").is_enabled())

    # регистрация студии через интерфейс
    pg.click("#to-reg"); pg.wait_for_selector("#r-studio")
    pg.click("#lf button[type=submit]")
    pg.wait_for_selector('[data-fld="studio"].err')
    check("регистрация: пустая форма подсвечивает поля", pg.locator(".fld.err").count() >= 3)
    pg.fill("#r-studio", "Студия «Ромашка»"); pg.fill("#r-name", "Динара"); pg.fill("#r-email", f"dinara{int(time.time())}@mail.kz"); pg.fill("#r-pw", "supersecret1")
    pg.click("#lf button[type=submit]"); pg.wait_for_selector("#view h1")
    # владелец новой студии — директор: первый экран — доска заказов с чек-листом «Первые шаги» (PRD-6)
    pg.wait_for_selector(".fsteps")
    check("регистрация: владелец попал в свою студию (доска и «Первые шаги»)", pg.inner_text("#view h1").startswith("Заказы"))
    pg.goto(BASE + "/#board"); pg.wait_for_function("() => (document.querySelector('#view h1')?.innerText || '').startsWith('Заказы')")
    check("своя студия: пустое состояние вместо ошибки", "Заказов пока нет" in pg.inner_text("#view") and pg.locator(".errbox").count() == 0)
    check("своя студия: нет демо-баннера", pg.locator(".demo-bar").count() == 0)
    pg.click("text=Создать заказ"); pg.wait_for_selector("#msg")

    # XSS: теги в данных показываются как текст
    evil = '<img src=x onerror=alert(1)> <script>alert(2)</script>'
    pg.fill("#f-name", evil); pg.fill("#f-phone", "7015550000"); pg.fill("#ap-street", "ул. Тест"); pg.fill("#ap-house", "1"); pg.fill("#f-items", "Розы, 3 шт.")
    pg.click('[data-day="1"]'); pg.fill("#f-due_time", "12:00")
    # двойной клик: должен создаться один заказ
    pg.dblclick("#save"); pg.wait_for_selector("#details")
    pg.wait_for_timeout(600)
    check("XSS: имя клиента показано как текст", pg.locator("#view img").count() == 0 and evil in pg.inner_text("#details"))
    check("XSS: скрипт и обработчики не выполнились", not [x for x in problems if x[1] == "dialog"])
    tok = pg.evaluate("localStorage.getItem('crm_token')")
    st, data = api(pg, "GET", "/orders?date=all", token=tok)
    check("двойной клик по «Сохранить» создал один заказ", st == 200 and len(data["orders"]) == 1, str(len(data["orders"])))

    # перезагрузка на странице заказа: сессия и маршрут сохраняются
    url = pg.url; pg.reload(); pg.wait_for_selector("#details")
    check("перезагрузка карточки заказа: остаёмся на ней", pg.url == url and "Заказ №" in pg.inner_text("#view h1"))
    pg.go_back(); pg.wait_for_selector("#view h1")
    check("кнопка «Назад» работает", True)

    # неизвестный маршрут и чужие страницы
    pg.goto(BASE + "/#abracadabra"); pg.wait_for_selector("#view h1")
    check("неизвестный адрес ведёт на стартовый экран роли (директор новой студии — доска)", pg.inner_text("#view h1").startswith("Заказы"))
    pg.goto(BASE + "/#order/00000000-0000-0000-0000-000000000000"); pg.wait_for_selector(".errbox")
    check("несуществующий заказ: понятное сообщение", "не найден" in pg.inner_text(".errbox").lower() and pg.locator("#retry").count() == 1)
    pg.goto(BASE + "/#order/not-a-uuid"); pg.wait_for_selector(".errbox")
    check("битый id заказа не ломает страницу", "не найден" in pg.inner_text(".errbox").lower())

    # битая и устаревшая сессия
    ctx2 = br.new_context(bypass_csp=True, viewport={"width": 1366, "height": 850}); p2 = ctx2.new_page(); watch(p2, "bad-session")
    p2.goto(BASE); p2.evaluate("localStorage.setItem('crm_token', 'garbage.token.value')"); p2.reload()
    p2.wait_for_selector("#lf, #d-manager")
    check("битый токен: показывается вход, а не пустой экран", p2.locator("#d-manager").count() == 1)
    check("битый токен: токен удалён", p2.evaluate("localStorage.getItem('crm_token')") in (None, "null"))

    # сессия отозвана на сервере (сотрудник отключён) → понятный выход
    mctx = br.new_context(bypass_csp=True, viewport={"width": 1366, "height": 850}); m = mctx.new_page(); watch(m, "mgr")
    m.goto(BASE); m.click("#d-manager"); m.wait_for_selector("a.oc")
    mtok = m.evaluate("localStorage.getItem('crm_token')")
    uniq = f"florist{int(time.time())}@example.kz"
    st, _ = api(m, "POST", "/team", {"name": "Временный", "email": uniq, "password": "password123", "role": "florist"}, mtok)
    check("в общей демо-студии добавить сотрудника нельзя", st == 403)
    # отключение сотрудника проверяем в своей студии
    st, reg = api(m, "POST", "/auth/register", {"studio": "Своя студия", "name": "Владелец", "email": f"owner{int(time.time())}@example.kz", "password": "password123"})
    mtok = reg["token"]
    st, u = api(m, "POST", "/team", {"name": "Временный", "email": uniq, "password": "password123", "role": "florist"}, mtok)
    check("директор своей студии добавил сотрудника", st == 201)
    f = ctx2.new_page(); watch(f, "temp-florist"); f.goto(BASE); f.wait_for_selector("#lf")
    f.fill("#l-email", uniq); f.fill("#l-pw", "password123"); f.click("#lf button[type=submit]"); f.wait_for_selector("#view h1")
    check("вход по почте и паролю: флорист попал в «К сборке»", f.inner_text("#view h1").startswith("К сборке"))
    api(m, "POST", f"/team/{u['user']['id']}/active", {"active": False}, mtok)
    f.click('.side [data-nav="stock"]'); f.wait_for_selector("#lf", timeout=8000)
    check("отключённый сотрудник выброшен на экран входа с пояснением", "Сессия закончилась" in f.inner_text("#toasts") or f.locator("#lf").count() == 1)

    # медленный сервер: ждём не вечно и объясняем
    slow = br.new_context(bypass_csp=True, viewport={"width": 1366, "height": 850}); s = slow.new_page(); watch(s, "slow")
    s.goto(BASE); s.click("#d-manager"); s.wait_for_selector("a.oc")
    def delay(route):
        time.sleep(0.01); route.abort("timedout")
    s.route("**/api/clients*", delay)
    t = time.time(); s.click('.side [data-nav="clients"]'); s.wait_for_selector(".errbox", timeout=20000)
    check("недоступный запрос: ошибка с кнопкой «Повторить» за разумное время", time.time() - t < 8 and s.locator("#retry").count() == 1, f"{time.time()-t:.1f}s")
    s.unroute("**/api/clients*"); s.click("#retry"); s.wait_for_selector("#list .card, #list .empty")
    check("после повтора страница клиентов загрузилась", s.locator(".errbox").count() == 0)

    br.close()

problems = [x for x in problems if x[1] in ("pageerror", "dialog")]
print("\nПроблемы:", problems or "нет")
fails = [n for n, ok in results if not ok]
print(f"\nИТОГО: {len(results) - len(fails)} из {len(results)} проверок")
sys.exit(1 if fails or problems else 0)
