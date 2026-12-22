"""Браузерная проверка редизайна карточки заказа на локальном стенде (http://127.0.0.1:8765)."""
import os
import sys
import random
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/redesign")
results, problems = [], []


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def check(name, ok, info=""):
    results.append((name, bool(ok), info))
    print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info and not ok else ""))
    if not ok:
        problems.append(f"{name}: {info}")


def watch(page, bag):
    page.on("console", lambda m: bag.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bag.append(f"pageerror: {e}"))
    page.add_init_script("document.addEventListener('securitypolicyviolation', e => console.error('CSP ' + e.violatedDirective + ' ' + e.blockedURI))")


def demo(page, role):
    page.goto(BASE + "/#login")
    page.evaluate("localStorage.clear()")
    page.goto(BASE + f"/?r={role}{uuid.uuid4().hex[:4]}#login")
    page.wait_for_selector(f"#d-{role}")
    page.click(f"#d-{role}")
    page.wait_for_selector(".shell")


def rnd_phone():
    return "70" + "".join(random.choice("0123456789") for _ in range(8))


SMALL = """() => [...document.querySelectorAll('button,a.btn,.chip,.seg button,input:not([type=hidden]):not([type=checkbox]),select,.tabbar a')]
  .filter(e => e.offsetParent && getComputedStyle(e).visibility !== 'hidden')
  .map(e => [e.id || e.textContent.trim().slice(0, 20) || e.tagName, Math.round(e.getBoundingClientRect().height)])
  .filter(([, h]) => h < 44)"""


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])

    # ---------- телефон: новый заказ с получателем, самовывозом и предоплатой ----------
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); bag = []; watch(pg, bag)
    demo(pg, "manager")
    pg.goto(BASE + "/#new"); pg.wait_for_selector("#form")
    check("все 7 каналов на экране нового заказа", pg.locator("#chs .chip").count() == 7)
    legends = pg.locator("#form legend").all_inner_texts()
    check("форма разбита на разделы: заказчик, получатель, получение, букет, оплата",
          [l.split("\n")[1].strip() for l in legends] == ["Заказчик", "Получатель", "Получение", "Букет", "Оплата"], str(legends))
    check("поля получателя скрыты, пока получает сам заказчик", not pg.is_visible("#f-recipient_name"))
    pg.screenshot(path=f"{OUT}/phone_new_top.png")
    # кнопка сохранения видна без прокрутки до конца формы
    pg.fill("#f-name", "Ержан Тест")
    box = pg.locator("#save-send").bounding_box()
    check("кнопка «Сохранить» прилипает внизу экрана (видна сразу)", box and box["y"] + box["height"] <= 844, str(box))
    pg.fill("#f-phone", rnd_phone())
    pg.click('[data-seg="rcp"] [data-val="other"]')
    check("«Другой человек» открывает поля получателя", pg.is_visible("#f-recipient_name"))
    pg.fill("#f-recipient_name", "Мама Ержана"); pg.fill("#f-recipient_phone", rnd_phone())
    pg.click('[data-seg="delivery"] [data-val="pickup"]')
    check("самовывоз прячет адрес", not pg.is_visible("#ap-street"))
    pg.click('[data-day="1"]'); pg.fill("#f-due_time", "11:30")
    pg.fill("#f-items", "Пионы, 9 шт.")
    pg.fill("#f-price", "30000"); pg.fill("#f-paid", "10000"); pg.select_option("#f-pay_method", "Kaspi")
    summ = norm(pg.inner_text("#paysum"))
    check("сводка оплаты: предоплата и остаток считаются сразу", "Предоплата" in summ and "20 000" in summ, summ)
    pg.fill("#f-paid", "40000")
    check("предупреждение, если внесено больше суммы", "больше суммы" in pg.inner_text("#paysum"))
    pg.click('[data-pq="full"]')
    check("«Оплачено полностью» подставляет всю сумму", pg.input_value("#f-paid") == "30000" and "Долга нет" in pg.inner_text("#paysum"))
    pg.fill("#f-paid", "10000")
    pg.locator("#paysum").scroll_into_view_if_needed()
    pg.screenshot(path=f"{OUT}/phone_new_payment.png")
    small = pg.evaluate(SMALL)
    check("телефон: все цели касания ≥ 44 px на экране нового заказа", not small, str(small[:6]))
    pg.click("#save")
    pg.wait_for_selector("#payment")
    det = pg.inner_text("#details"); pay = norm(pg.inner_text("#payment"))
    check("карточка: заказчик и получатель раздельно", "ЗАКАЗЧИК" in det.upper() and "Мама Ержана" in det and "Ержан Тест" in det, det[:200])
    check("карточка: самовывоз без адреса", "Заберут в студии" in det and "САМОВЫВОЗ" in det.upper())
    check("карточка: внесено, способ и остаток", "10 000 ₸ · Kaspi" in pay and "20 000" in pay, pay)
    pg.screenshot(path=f"{OUT}/phone_order.png", full_page=True)
    # отметить оплату остатка — шторка снизу
    pg.click('[data-act="pay"]'); pg.wait_for_selector("#x-amount")
    mb = pg.locator(".modal").bounding_box()
    check("окно на телефоне открывается снизу", mb and abs(mb["y"] + mb["height"] - 844) < 2, str(mb))
    check("в окне оплаты подставлен остаток", pg.input_value("#x-amount") == "20000")
    pg.screenshot(path=f"{OUT}/phone_pay_sheet.png")
    pg.click(".modal .btn.pri"); pg.wait_for_timeout(800)
    check("после доплаты — «Оплачено»", "Оплачено" in pg.inner_text("#payment") and not pg.is_visible('[data-act="pay"]'))
    hist = pg.inner_text(".tl")
    check("в истории видно: Внесено и Оплата", "Внесено" in hist and "Оплата" in hist, hist[:200])
    pg.goto(BASE + "/#board"); pg.wait_for_selector("a.oc")
    pg.click('[data-d="tomorrow"]'); pg.wait_for_timeout(600)
    card = pg.locator("a.oc", has_text="Ержан Тест").inner_text()
    check("доска: получатель и самовывоз на карточке", "Получатель: Мама Ержана" in card and "Самовывоз" in card, card)
    nurlan = norm(pg.locator("a.oc", has_text="Нурлан").inner_text())
    check("доска: предоплата суммой («10 000 ₸ из 36 000 ₸»)", "Предоплата 10 000 ₸ из 36 000 ₸" in nurlan, nurlan)
    pg.screenshot(path=f"{OUT}/phone_board.png")
    pg.click('[data-d="today"]'); pg.fill("#q", "Нурлан"); pg.wait_for_timeout(900)
    check("поиск находит заказ на другую дату", pg.locator("a.oc", has_text="Нурлан").count() == 1 and "Поиск по всем датам" in pg.inner_text("#head"))
    pg.fill("#q", ""); pg.wait_for_timeout(600)
    check("в шапке телефона нет «Выйти» (выход — в «Ещё»)", pg.query_selector(".mobbar button") is None)
    pg.goto(BASE + "/#more"); pg.wait_for_selector("#lo")
    check("«Выйти» есть в «Ещё»", pg.is_visible("#lo"))
    check("телефон: консоль и CSP чистые", not bag, str(bag[:3]))
    ctx.close()

    # ---------- компьютер: редактирование, фокус в окнах, ссылка «к содержимому» ----------
    ctx = br.new_context(viewport={"width": 1366, "height": 900})
    pg = ctx.new_page(); bag = []; watch(pg, bag)
    demo(pg, "manager")
    pg.goto(BASE + "/#new"); pg.wait_for_selector("#form")
    pg.screenshot(path=f"{OUT}/desk_new.png", full_page=True)
    pg.keyboard.press("Tab")
    check("первый Tab — ссылка «Перейти к содержимому»", pg.evaluate("document.activeElement.id") == "skip")
    pg.keyboard.press("Enter")
    check("ссылка переводит фокус на содержимое", pg.evaluate("document.activeElement.id") == "main")
    # разбор: «заберу сама» → самовывоз
    pg.fill("#msg", "Добрый день! 9 пионов на завтра к 15:00, заберу сама. +7 701 222 33 44")
    pg.fill("#client", "Асель П.")
    pg.click("#parse")
    for _ in range(40):
        if pg.input_value("#f-items"):
            break
        pg.wait_for_timeout(100)
    check("разбор переписки: «заберу сама» → самовывоз",
          pg.get_attribute('[data-seg="delivery"] [data-val="pickup"]', "aria-pressed") == "true" and not pg.is_visible("#ap-street"))
    # открыть заказ Алии (получатель — мама) и изменить
    pg.goto(BASE + "/#board"); pg.wait_for_selector("a.oc")
    pg.locator("a.oc", has_text="Алия").first.click(); pg.wait_for_selector("#details")
    det = pg.inner_text("#details")
    check("сид: у заказа Алии получатель «Гульнара (мама)»", "Гульнара (мама)" in det, det[:200])
    pg.screenshot(path=f"{OUT}/desk_order.png", full_page=True)
    pg.click('[data-act="edit"]'); pg.wait_for_selector("#f-recipient_name")
    check("редактирование: получатель раскрыт и заполнен", pg.is_visible("#f-recipient_name") and pg.input_value("#f-recipient_name") == "Гульнара (мама)")
    check("редактирование: блок оплаты не дублируется", not pg.is_visible("#payment"))
    pg.click('[data-seg="rcp"] [data-val="self"]')
    pg.click("#save"); pg.wait_for_selector("#payment")
    det = pg.inner_text("#details")
    check("«Сам заказчик» очищает получателя", "Сам заказчик" in det and "Гульнара" not in det, det[:200])
    # окно: фокус внутри и возврат
    pg.click('[data-act="cancel"]'); pg.wait_for_selector(".modal")
    for _ in range(6):
        pg.keyboard.press("Tab")
    check("окно держит фокус внутри (Tab по кругу)", pg.evaluate("!!document.activeElement.closest('.modal')"))
    pg.keyboard.press("Escape")
    check("после закрытия окна фокус возвращается на кнопку", pg.evaluate("document.activeElement.dataset.act") == "cancel")
    check("компьютер: консоль и CSP чистые", not bag, str(bag[:3]))
    ctx.close()

    # ---------- флорист: видит способ получения и кому букет, но не деньги ----------
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); bag = []; watch(pg, bag)
    demo(pg, "florist")
    pg.wait_for_selector("a.fcard")
    pg.locator("a.fcard", has_text="Розы красные").first.click(); pg.wait_for_selector(".big-time")
    txt = pg.inner_text("#view")
    check("флорист: «Доставка курьером» и «Кому букет»", "Доставка курьером" in txt and "Кому букет" in txt, txt[:300])
    check("флорист: без денег и телефонов", "₸" not in txt and "+7" not in txt)
    pg.screenshot(path=f"{OUT}/phone_florist.png", full_page=True)
    check("флорист: консоль чистая", not bag, str(bag[:3]))
    ctx.close()

    # ---------- директор: нижнее меню, долги, ведомость карточками ----------
    ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); bag = []; watch(pg, bag)
    demo(pg, "director")
    tabs = pg.locator(".tabbar a").all_inner_texts()
    check("директор: нижнее меню Обзор · Заказы · Новый · Деньги · Ещё", [t.strip() for t in tabs] == ["Обзор", "Заказы", "Новый", "Деньги", "Ещё"], str(tabs))
    pg.goto(BASE + "/#payroll"); pg.wait_for_selector(".tbl")
    sw = pg.evaluate("document.documentElement.scrollWidth")
    check("ведомость на телефоне без горизонтальной прокрутки", sw <= 390, str(sw))
    check("расшифровка сокращений на странице зарплаты", pg.is_visible(".gloss summary"))
    pg.screenshot(path=f"{OUT}/phone_payroll.png", full_page=True)
    pg.goto(BASE + "/#reports"); pg.wait_for_selector(".tbl")
    sw = pg.evaluate("document.documentElement.scrollWidth")
    check("отчёт P&L на телефоне без горизонтальной прокрутки", sw <= 390, str(sw))
    check("директор: консоль чистая", not bag, str(bag[:3]))
    ctx.close()
    br.close()

print(f"\nИТОГО: {sum(r[1] for r in results)} из {len(results)}")
for x in problems:
    print("  -", x)
sys.exit(0 if all(r[1] for r in results) and not problems else 1)
