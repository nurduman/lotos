"""Профили клиентов: «Скоро праздники» на доске, профиль заказчика (аналитика, получатели, даты, адреса), профиль получателя.
Запуск: bash scripts/devserver.sh && python3 e2e/profiles.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/profiles")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def wait_text(pg, sel, text, ms=8000):
    for _ in range(ms // 200):
        if pg.query_selector(sel) and text in norm(pg.inner_text(sel)):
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
    mg.on("pageerror", lambda e: errs.append(str(e))); mg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "422" not in m.text else None)
    demo(mg, "manager")
    mg.wait_for_selector("#list .cols")
    check("доска: «Скоро праздники» — пора связаться", wait_text(mg, "#rem", "Скоро праздники") and wait_text(mg, "#rem", "Годовщина свадьбы"), norm(mg.inner_text("#rem")))
    rem = norm(mg.inner_text("#rem"))
    check("на доске только те, по которым пора связаться (≤ 3 дней)", "через 2 дня" in rem and "через 10 дней" not in rem, rem)
    mg.screenshot(path=f"{OUT}/board_reminders.png")
    mg.locator("#rem [data-rnew]").first.click(); mg.wait_for_selector("#f-name")
    check("«Новый заказ» из напоминания: заказчик, получатель и дата праздника",
          mg.input_value("#f-name") == "Нурлан М." and mg.input_value("#f-recipient_name") == "Жанар М." and mg.input_value("#f-due_date") != "",
          (mg.input_value("#f-name"), mg.input_value("#f-recipient_name"), mg.input_value("#f-due_date")))
    mg.goto(BASE + f"/?x={uuid.uuid4().hex[:4]}#board"); mg.wait_for_selector("#rem [data-rdone]")
    mg.locator("#rem [data-rdone]").first.click()
    check("«Связались» убирает напоминание", wait_text(mg, ".toast", "до следующего года"))
    # клиенты: полный список праздников
    mg.goto(BASE + "/#clients"); mg.wait_for_selector("#list .list-row")
    check("клиенты: праздники на 2 недели", wait_text(mg, "#rem", "День рождения мамы") and wait_text(mg, "#rem", "через 10 дней"), norm(mg.inner_text("#rem")))
    # профиль заказчика
    mg.fill("#q", "Алия"); mg.wait_for_selector("a.list-row:has-text('Алия')")
    mg.locator("a.list-row", has_text="Алия").click(); mg.wait_for_selector("#recs")
    kp = norm(mg.inner_text(".kpis"))
    check("аналитика: заказы, сумма, средний чек, долг", "Заказов" in kp and "48 000 ₸" in kp and "24 000 ₸" in kp and "Не оплачено" in kp, kp)
    check("кому дарит: мама из прошлого заказа", "Гульнара (мама)" in mg.inner_text("#recs"))
    check("важные даты: день рождения мамы с возрастом", "День рождения мамы" in mg.inner_text("#dates"))
    check("адреса доставки из заказов", "Абая 12" in mg.inner_text("#view"))
    mg.fill("#dt-title", "8 Марта"); mg.fill("#dt-date", "2026-03-08"); mg.check("#dt-noyear"); mg.click("#datef button[type=submit]")
    check("дата добавлена", wait_text(mg, "#dates", "8 Марта") and wait_text(mg, "#dates", "08.03"))
    mg.fill("#dt-title", ""); mg.click("#datef button[type=submit]")
    check("ошибка у поля, если не заполнено", wait_text(mg, '#datef [data-fld="title"]', "Что за дата"))
    n = mg.locator("#dates [data-ddel]").count()
    mg.locator("#dates .list-row", has_text="8 Марта").locator("[data-ddel]").click()
    check("дата удалена", wait_text(mg, ".toast", "Дата удалена") and mg.locator("#dates [data-ddel]").count() == n - 1)
    mg.fill("#note", "Любит пионы"); mg.click("#saveC")
    check("заметка о клиенте сохранена", wait_text(mg, ".toast", "Заметка сохранена"))
    mg.screenshot(path=f"{OUT}/client_profile.png", full_page=True)
    # профиль получателя
    mg.locator("#recs a.grow").first.click(); mg.wait_for_selector("#rnote")
    check("получатель: заказы и заказчик", "Алия К." in mg.inner_text("#view") and "Букетов" in mg.inner_text(".kpis"))
    mg.fill("#rnote", "Аллергия на лилии"); mg.click("#saveR")
    check("заметка о получателе сохранена", wait_text(mg, ".toast", "Сохранено"))
    mg.click("#again"); mg.wait_for_selector("#f-name")
    check("«Новый заказ для получателя» подставляет получателя и состав", mg.input_value("#f-recipient_name") == "Гульнара (мама)" and "Розы" in mg.input_value("#f-items"))
    # телефон
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.wait_for_selector("#list .cols"); wait_text(ph, "#rem", "Скоро праздники")
    ov = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: доска с напоминаниями без горизонтальной прокрутки", ov <= 0, ov)
    ph.screenshot(path=f"{OUT}/board_mobile.png")
    ph.goto(BASE + "/#clients"); ph.wait_for_selector("#list .list-row"); ph.locator("#list a.list-row", has_text="Алия").click(); ph.wait_for_selector("#recs")
    ov = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: профиль без горизонтальной прокрутки", ov <= 0, ov)
    ph.screenshot(path=f"{OUT}/client_mobile.png", full_page=True)
    # флорист: нет напоминаний и профилей
    fl = b.new_page(**p.devices["iPhone 13"]); demo(fl, "florist")
    fl.goto(BASE + "/#clients"); fl.wait_for_selector("#view h1")
    check("флорист не видит клиентов и праздники", "Скоро праздники" not in fl.inner_text("#view"))
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
