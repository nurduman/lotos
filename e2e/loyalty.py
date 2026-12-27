"""Скидки и бонусы: постоянный клиент в новом заказе, личная скидка, оплата бонусами, наценка/скидка к составу,
возврат бонусов при отмене, профиль клиента, правила бонусов у директора. Запуск: bash scripts/devserver.sh && python3 e2e/loyalty.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/loyalty")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def wait_text(pg, sel, text, ms=8000):
    """Текст в любом из подходящих элементов (всплывающих сообщений может быть несколько сразу)."""
    for _ in range(ms // 200):
        if any(text in norm(t) for t in pg.locator(sel).all_inner_texts()):
            return True
        pg.wait_for_timeout(200)
    return False


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900})
    mg.on("pageerror", lambda e: errs.append(str(e)))
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "422" not in m.text else None)
    demo(mg, "manager")
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#f-phone")
    # состав: 8 пионов по 2 500 = 20 000
    mg.click("#line-add")
    mg.locator("[data-li=item]").last.type("Пионы"); mg.keyboard.press("Enter")
    mg.locator("[data-li=qty]").last.fill("8")
    check("сумма заказа = расчётная цена состава", mg.input_value("#f-price") == "20000", mg.input_value("#f-price"))
    mg.fill("#f-name", "Нурлан М."); mg.fill("#f-phone", "+7 700 000 00 08")
    check("узнали постоянного клиента: скидка и бонусы", wait_text(mg, "#loyal", "Постоянный клиент") and wait_text(mg, "#loyal", "личная скидка 10 %")
          and wait_text(mg, "#loyal", "бонусов 2 000"), norm(mg.inner_text("#loyal")))
    mg.click("#loyal [data-disc]")
    check("скидка 10 % применена к цене состава", mg.input_value("#f-price") == "18000", mg.input_value("#f-price"))
    check("видно: продаётся со скидкой к составу", wait_text(mg, "#price-hint", "скидка −10 % (−2 000 ₸)"), norm(mg.inner_text("#price-hint")))
    mg.click("#loyal [data-bmax]")
    check("бонусы списаны: к оплате меньше на 2 000", mg.input_value("#f-bonus_used") == "2000" and mg.input_value("#f-price") == "16000",
          (mg.input_value("#f-bonus_used"), mg.input_value("#f-price")))
    check("в оплате: цена − бонусы = к оплате", wait_text(mg, "#paysum", "Цена 18 000 ₸ − бонусы 2 000 ₸ = к оплате 16 000 ₸"), norm(mg.inner_text("#paysum")))
    check("скидка к составу не меняется от бонусов", "скидка −10 %" in norm(mg.inner_text("#price-hint")))
    mg.click("[data-day='1']"); mg.fill("#f-due_time", "21:30"); mg.fill("#ap-street", "ул. Бонусная"); mg.fill("#ap-house", "5")
    mg.screenshot(path=f"{OUT}/new_order_loyalty.png", full_page=True)
    mg.click("#save")
    for _ in range(40):  # похожий заказ на эту дату — подтверждаем, что это новый
        if mg.query_selector("#payment"):
            break
        btn = mg.query_selector("#dup button.pri, #dup [data-dup-ok]")
        if btn:
            btn.click()
        mg.wait_for_timeout(250)
    mg.wait_for_selector("#payment", timeout=15000)
    pay, bq = norm(mg.inner_text("#payment")), norm(mg.inner_text("#s-bouquet"))
    check("заказ: цена букета, оплачено бонусами, к оплате", "Цена букета18 000 ₸" in pay.replace("\n", "") and "−2 000 ₸" in pay and "16 000 ₸" in pay, pay)
    check("заказ: продаётся со скидкой к составу", "скидка −10 %" in bq, bq)
    oid = mg.url.split("/")[-1]
    mg.screenshot(path=f"{OUT}/order_loyalty.png", full_page=True)
    # цену подняли — видно наценку
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#f-price")
    mg.fill("#f-price", "21000"); mg.dispatch_event("#f-price", "input")
    check("правка: наценка к составу", wait_text(mg, "#price-hint", "наценка +15 % (+3 000 ₸)"), norm(mg.inner_text("#price-hint")))
    mg.click("#save"); mg.wait_for_selector("#payment", timeout=15000)
    check("наценка сохранилась", "наценка +15 %" in norm(mg.inner_text("#s-bouquet")))
    # отмена: бонусы обратно
    mg.click('[data-act="cancel"]'); mg.wait_for_selector("#rs")
    check("в окне отмены сказано, что бонусы вернутся", "вернутся клиенту" in norm(mg.inner_text(".modal")))
    mg.locator(".modal button", has_text="Отменить заказ").click()
    check("заказ отменён", wait_text(mg, "#view .alert", "Заказ отменён", 15000))
    # профиль: бонусы и скидка
    mg.goto(BASE + "/#clients"); mg.wait_for_selector("#list .list-row"); mg.fill("#q", "Нурлан")
    mg.wait_for_selector("a.list-row:has-text('Нурлан')"); mg.locator("a.list-row", has_text="Нурлан").click(); mg.wait_for_selector("#loy")
    loy = norm(mg.inner_text("#loy"))
    check("профиль: бонусы вернулись после отмены", "2 000" in loy and "Возврат бонусов" in loy and "Оплата бонусами" in loy, loy)
    check("профиль: менеджер не видит ручного начисления", mg.query_selector("#bonf") is None)
    mg.fill("#disc", "15"); mg.click("#discf button")
    check("личная скидка сохранена", wait_text(mg, ".toast", "Личная скидка 15 %"))
    mg.fill("#disc", "70"); mg.click("#discf button")
    check("скидка больше 50 % — ошибка у поля", wait_text(mg, '#discf [data-fld="discount_pct"]', "От 0 до 50"))
    mg.screenshot(path=f"{OUT}/client_loyalty.png", full_page=True)
    # директор: правила бонусов (в демо — только просмотр) и ручное начисление
    dr = b.new_page(viewport={"width": 1366, "height": 900}); dr.on("pageerror", lambda e: errs.append(str(e)))
    demo(dr, "director")
    dr.goto(BASE + "/#clients"); dr.wait_for_selector("#loyBtn"); dr.click("#loyBtn"); dr.wait_for_selector("#cb")
    check("директор: правила бонусов в «Клиентах», в демо не меняются", dr.input_value("#cb") == "5" and dr.is_disabled("#cb") and dr.locator(".modal button", has_text="Сохранить").count() == 0)
    dr.keyboard.press("Escape"); dr.wait_for_timeout(300)
    dr.goto(BASE + "/#clients"); dr.wait_for_selector("#list .list-row"); dr.fill("#q", "Нурлан")
    dr.wait_for_selector("a.list-row:has-text('Нурлан')"); dr.locator("a.list-row", has_text="Нурлан").click(); dr.wait_for_selector("#loy")
    dr.click("#loy summary"); dr.fill("#bon-d", "500"); dr.click("#bonf button[type=submit]")
    check("без причины — ошибка у поля", wait_text(dr, '#bonf [data-fld="note"]', "Укажите причину"))
    dr.fill("#bon-n", "Подарок на Новый год"); dr.click("#bonf button[type=submit]")
    check("директор начислил бонусы вручную", wait_text(dr, ".toast", "Бонусов на счёте: 2 500") and wait_text(dr, "#loy", "Подарок на Новый год"))
    # телефон
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + f"/?m={uuid.uuid4().hex[:4]}#new"); ph.wait_for_selector("#f-phone")
    ph.fill("#f-phone", "+7 700 000 00 08"); wait_text(ph, "#loyal", "Постоянный клиент"); ph.locator("#loyal").scroll_into_view_if_needed()
    ov = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: блок постоянного клиента без горизонтальной прокрутки", ov <= 0, ov)
    ph.screenshot(path=f"{OUT}/new_order_mobile.png")
    # флорист бонусов не видит
    fl = b.new_page(viewport={"width": 1366, "height": 900}); demo(fl, "florist")
    r = fl.evaluate("""async id => { const r = await fetch('/api/orders?date=all', {headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token')}}); return await r.text(); }""", oid)
    check("флорист: в заказах нет бонусов и цен", "bonus_used" not in r and "price_vs_lines" not in r)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
