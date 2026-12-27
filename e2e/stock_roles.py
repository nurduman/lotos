"""Браузерная проверка: состав из склада и сумма, открытка, каналы студии, роли и совмещение менеджер + флорист."""
import os
import sys
import uuid

import requests
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/stock_roles")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def watch(page, bag):
    page.on("console", lambda m: bag.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bag.append(f"pageerror: {e}"))
    page.add_init_script("document.addEventListener('securitypolicyviolation', e => console.error('CSP ' + e.violatedDirective))")


def wait_text(page, sel, text, ms=10000):
    for _ in range(ms // 200):
        if page.query_selector(sel) and text in norm(page.inner_text(sel)):
            return True
        page.wait_for_timeout(200)
    return False


def demo(page, role):
    page.goto(BASE + "/#login")
    page.evaluate("localStorage.clear()")
    page.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    page.wait_for_selector(f"#d-{role}")
    page.click(f"#d-{role}")
    page.wait_for_selector(".shell")


def as_token(page, token, hash_):
    page.goto(BASE + "/#login")
    page.evaluate(f"localStorage.setItem('crm_token', '{token}')")
    page.goto(BASE + f"/?t={uuid.uuid4().hex[:4]}#{hash_}")
    page.wait_for_selector(".shell")


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth - innerWidth")


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    errs = []

    # ---------- менеджер на компьютере: заказ из склада ----------
    mg = b.new_page(viewport={"width": 1366, "height": 900}); watch(mg, errs)
    demo(mg, "manager")
    mg.goto(BASE + "/#new"); mg.wait_for_selector("#form")
    check("канал по умолчанию — первый в списке студии", mg.get_attribute("#chs .chip.on", "data-ch") == "Instagram")
    card = mg.query_selector("#f-card")
    check("открытка — многострочное поле на 4 строки, до 500 символов",
          card.evaluate("e => e.tagName") == "TEXTAREA" and card.get_attribute("rows") == "4" and card.get_attribute("maxlength") == "500")
    mg.click("#line-add")
    mg.locator("[data-li=item]").last.type("Розы кр")
    check("в подсказке — остаток и цена", wait_text(mg, ".pick-list:not(.hide)", "40 шт · 900"), norm(mg.inner_text(".pick-list:not(.hide)")))
    mg.keyboard.press("Enter")
    mg.locator("[data-li=qty]").last.fill("5")
    check("цена сразу расчётная по цветам", mg.input_value("#f-price") == "4500", mg.input_value("#f-price"))
    check("подсказка «Расчётная: цветы 4 500 ₸» и «Изменить цену»", wait_text(mg, "#price-hint", "Расчётная: цветы 4 500 ₸") and wait_text(mg, "#price-hint", "Изменить цену"), norm(mg.inner_text("#price-hint")))
    mg.click("#mat-add")
    mg.locator("#mat-box [data-li=item]").last.click(); mg.wait_for_timeout(200)
    mopts = mg.evaluate("[...document.querySelectorAll('.pick-list:not(.hide) [role=option] b')].map(b => b.textContent)")
    check("в материалах — только материалы", any(o.startswith("Лента атласная") for o in mopts) and not any(o.startswith("Розы") for o in mopts), mopts)
    mg.locator("#mat-box [data-li=item]").last.type("лента"); mg.keyboard.press("Enter")
    check("лента не меняет цену по цветам", wait_text(mg, "#lines-sum", "По цветам: 4 500 ₸"), norm(mg.inner_text("#lines-sum")))
    check("строка цветка показывает сумму позиции", "4 500 ₸" in norm(mg.locator("#lines-box .line-sum").last.inner_text()))
    mg.locator("#lines-box [data-li=qty]").first.fill("50")
    check("предупреждение, если на складе меньше", wait_text(mg, "#lines-box", "На складе только 40 шт"))
    mg.locator("#lines-box [data-li=qty]").first.fill("5")
    mg.click("#price-change"); mg.fill("#f-price", "6000")  # своя цена
    mg.locator("#lines-box [data-li=qty]").first.fill("6")
    check("свою цену менеджера состав не перезаписывает", mg.input_value("#f-price") == "6000")
    check("видна наценка к расчётной и «Вернуть расчётную»", wait_text(mg, "#price-hint", "наценка +11,1 %") and wait_text(mg, "#price-hint", "Вернуть расчётную"), norm(mg.inner_text("#price-hint")))
    mg.fill("#f-name", "Проверка Состава"); mg.fill("#f-phone", "+7 701 555 11 22")
    mg.click("[data-day='1']"); mg.fill("#f-due_time", "15:00"); mg.fill("#ap-street", "ул. Склада"); mg.fill("#ap-house", "1")
    mg.fill("#f-card", "С днём рождения!\nОбнимаем, твои коллеги")
    mg.screenshot(path=f"{OUT}/new_order_lines.png", full_page=True)
    mg.click("#save-send")
    mg.wait_for_selector("#details", timeout=15000)
    det = norm(mg.inner_text("#details"))
    check("в заказе — состав со склада и сумма по ценам склада", "Розы красные × 6 шт" in det and "По цветам: 5 400 ₸" in det, det[:400])
    check("открытка сохранилась с переносом строки", "Обнимаем, твои коллеги" in det)
    oid = mg.url.split("/")[-1]
    mg.screenshot(path=f"{OUT}/order_lines.png", full_page=True)
    mg.goto(BASE + "/#board"); mg.wait_for_selector("[data-d=tomorrow]"); mg.click("[data-d=tomorrow]")
    check("заказ на доске показывает состав", wait_text(mg, "#list", "Розы красные × 6 шт"), norm(mg.inner_text("#list"))[:300])
    mg.goto(BASE + f"/#order/{oid}"); mg.wait_for_selector("#details")
    # правка состава
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#lines-box .line")
    check("в правке состав подставлен: цветок и материал по своим группам", mg.locator("#lines-box .line").count() == 1 and mg.locator("#mat-box .line").count() == 1)
    mg.locator("[data-li=del]").last.click()
    mg.click("#save")
    check("правка состава сохранилась и попала в историю", wait_text(mg, ".tl", "Цветы и материалы"))

    # ---------- флорист на телефоне ----------
    fl = b.new_page(**p.devices["iPhone 13"]); watch(fl, errs)
    demo(fl, "florist")
    fl.goto(BASE + f"/#work/{oid}"); fl.wait_for_selector(".lines-list")
    txt = norm(fl.inner_text("#view"))
    check("флорист видит цветы и количество крупно, без цен", "Розы красные" in txt and "6 шт" in txt and "5 700" not in txt)
    check("открытка у флориста — целиком", "Обнимаем, твои коллеги" in txt)
    fl.screenshot(path=f"{OUT}/florist_lines.png", full_page=True)

    # ---------- телефон менеджера: форма без горизонтальной прокрутки ----------
    mm = b.new_page(**p.devices["iPhone 13"]); watch(mm, errs)
    demo(mm, "manager")
    mm.goto(BASE + "/#new"); mm.wait_for_selector("#form")
    mm.click("#line-add"); mm.click("#line-add")
    check("телефон: строки состава без горизонтальной прокрутки", overflow(mm) <= 0, overflow(mm))
    h = mm.locator("[data-li=qty]").first.bounding_box()["height"]
    check("телефон: поле количества не меньше 44 px", h >= 44, h)
    mm.locator("#lines-box").scroll_into_view_if_needed()
    mm.screenshot(path=f"{OUT}/mobile_lines.png")

    # ---------- директор демо: роли, каналы только для чтения ----------
    dr = b.new_page(viewport={"width": 1366, "height": 900}); watch(dr, errs)
    demo(dr, "director")
    dr.goto(BASE + "/#roles"); dr.wait_for_selector(".rights")
    check("страница «Роли и права»: таблица прав", dr.locator(".rights tbody tr").count() == 12)
    dr.screenshot(path=f"{OUT}/roles.png", full_page=True)
    dr.goto(BASE + "/#channels"); dr.wait_for_selector(".chan-list")
    check("каналы в демо — только чтение", not dr.query_selector("#chsave") and "не меняется" in dr.inner_text("#view"))

    # ---------- своя студия: каналы и совмещение ролей ----------
    em = f"owner-{uuid.uuid4().hex[:8]}@studio.kz"
    reg = requests.post(BASE + "/api/auth/register", json={"studio": "Проверка ролей", "name": "Владелец", "email": em, "password": "longpassword"},
                        headers={"cf-connecting-ip": f"10.77.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"}).json()
    ow = b.new_page(viewport={"width": 1366, "height": 900}); watch(ow, errs)
    as_token(ow, reg["token"], "channels"); ow.wait_for_selector(".chan-list")
    ow.click('[data-add="Wolt"]'); ow.fill("#chn", "Свой сайт"); ow.press("#chn", "Enter")
    ow.click('[data-rm="2"]')  # убрать Telegram
    ow.click("#chsave")
    check("каналы сохранены", wait_text(ow, "#toasts", "Список каналов сохранён") or wait_text(ow, "body", "Список каналов сохранён"))
    ow.screenshot(path=f"{OUT}/channels.png", full_page=True)
    ow.goto(BASE + "/#new"); ow.wait_for_selector("#chs")
    chips = ow.locator("#chs [data-ch]").all_inner_texts()
    check("в новом заказе — свой список каналов", "Wolt" in chips and "Свой сайт" in chips and "Telegram" not in chips, chips)
    # добавить менеджера, который ещё и флорист
    ow.goto(BASE + "/#team"); ow.wait_for_selector(".add-pw summary"); ow.click(".add-pw summary"); ow.wait_for_selector("#tf")
    me = f"mgr-{uuid.uuid4().hex[:8]}@studio.kz"
    ow.fill("#t-name", "Айгуль"); ow.fill("#t-email", me); ow.fill("#t-pw", "password123")
    ow.select_option("#t-role", "manager")
    check("при роли «Менеджер» появляется «ещё и флорист»", ow.is_visible("#t-also-box"))
    ow.check("#t-also"); ow.click("#tf button[type=submit]")
    check("в списке — «Менеджер и флорист»", wait_text(ow, "#view", "Айгуль") and ow.locator("[data-also]:checked").count() == 1)
    ow.screenshot(path=f"{OUT}/team.png", full_page=True)
    tok = requests.post(BASE + "/api/auth/login", json={"email": me, "password": "password123"}).json()["token"]
    am = b.new_page(**p.devices["iPhone 13"]); watch(am, errs)
    as_token(am, tok, "board")
    tabs = am.locator(".tabbar [data-nav]").all_inner_texts()
    check("телефон менеджера-флориста: вкладка «Сборка»", any("Сборка" in t for t in tabs), tabs)
    check("подпись роли — «Менеджер и флорист»", "Менеджер и флорист" in am.inner_text(".mob-me"))
    am.goto(BASE + "/#assembly"); am.wait_for_selector("#tabs")
    check("раздел «К сборке» открывается", "К сборке" in am.inner_text("#view"))
    am.screenshot(path=f"{OUT}/mgr_florist_tabs.png")
    # снять совмещение — вкладка пропадает
    ow.locator(".list-row", has_text="Айгуль").locator("[data-also]").uncheck()
    ow.wait_for_timeout(800)
    am.goto(BASE + f"/?x={uuid.uuid4().hex[:4]}#board"); am.wait_for_selector(".shell")
    tabs = am.locator(".tabbar [data-nav]").all_inner_texts()
    check("после снятия отметки «Сборки» нет", not any("Сборка" in t for t in tabs), tabs)
    am.goto(BASE + "/#assembly"); am.wait_for_timeout(600)
    check("и прямой адрес «К сборке» не пускает", "#board" in am.url)

    # ---------- площадки: Kaspi ----------
    ow.goto(BASE + "/#integrations"); ow.wait_for_selector("#kf")
    check("Kaspi: не подключён, есть поле токена", "Не подключён" in ow.inner_text("#kaspi") and ow.get_attribute("#k-token", "type") == "password")
    ow.fill("#k-token", "плохой"); ow.click("#kf button[type=submit]")
    check("Kaspi: неверный токен — ошибка у поля", wait_text(ow, "#kf", "Скопируйте токен"))
    ow.fill("#k-token", "kaspiTokenForUiCheck0123456789"); ow.click("#kf button[type=submit]")
    check("Kaspi: подключён, токен скрыт", wait_text(ow, "#kaspi", "Подключён") and "••••6789" in ow.inner_text("#kaspi") and "kaspiTokenForUiCheck" not in ow.content())
    t0 = __import__("time").time()
    ow.click("#ksync")
    ok = wait_text(ow, "#kaspi", "Что-то пошло не так", 15000)
    took = __import__("time").time() - t0
    check("Kaspi недоступен: понятная ошибка, ответ не дольше 10 с", ok and took < 10, f"{took:.1f} c")
    ow.screenshot(path=f"{OUT}/integrations.png", full_page=True)
    ow.click("#kdel"); check("Kaspi: отключение", wait_text(ow, "#kaspi", "Не подключён"))

    noise = [e for e in errs if "недоступен" not in e and "status of 422" not in e]  # 422 — намеренно неверный токен
    check("консоль и CSP чистые", not noise, noise[:5])
    b.close()

print(f"\nИТОГО: {sum(results)} из {len(results)}")
sys.exit(0 if all(results) else 1)
