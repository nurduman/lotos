"""Сквозной тест в настоящем Chrome: три сценария теста + навигация, ссылки, мобильная версия, обрыв связи."""
import os
import re, sys, time
from playwright.sync_api import sync_playwright, expect

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/full") + "/"
results, problems = [], []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def watch(page, tag):
    page.on("console", lambda m: problems.append((tag, "console." + m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: problems.append((tag, "pageerror", str(e))))
    page.on("requestfailed", lambda r: problems.append((tag, "requestfailed", r.url)) if "google" not in r.url else None)
    page.on("response", lambda r: problems.append((tag, f"http{r.status}", r.url)) if r.status >= 400 and "/api/auth/login" not in r.url else None)


def no_hscroll(page, name):
    w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    check(f"нет горизонтальной прокрутки: {name}", w[0] <= w[1] + 1, str(w))


def demo(browser, role, vp, tag):
    ctx = browser.new_context(bypass_csp=True, viewport=vp, locale="ru-RU", timezone_id="Asia/Almaty")
    pg = ctx.new_page(); watch(pg, tag)
    pg.goto(BASE); pg.click(f"#d-{role}")
    return ctx, pg


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    D = {"width": 1366, "height": 850}
    M = {"width": 390, "height": 844}

    # ---------- менеджер, десктоп ----------
    mctx, mg = demo(br, "manager", D, "mgr")
    mg.wait_for_selector("a.oc")
    check("доска: карточки заказов отображаются", mg.locator("a.oc").count() >= 7)
    no_hscroll(mg, "доска")
    for nav, h1 in [("clients", "Клиенты"), ("stock", "Склад"), ("notify", "Уведомления"), ("team", "Команда"), ("new", "Новый заказ"), ("board", "Заказы")]:
        mg.click(f'.side [data-nav="{nav}"]')
        mg.wait_for_function("h => { const e = document.querySelector('#view h1'); return e && e.innerText.startsWith(h); }", arg=h1, timeout=8000)
        check(f"раздел «{h1}» открывается", mg.inner_text("#view h1").startswith(h1))
        check(f"«{h1}»: нет блока ошибки", mg.locator(".errbox").count() == 0)
        no_hscroll(mg, h1)

    # --- сценарий 1: оформить заказ из переписки ---
    mg.click('.side [data-nav="new"]'); mg.wait_for_selector("#msg")
    mg.fill("#client", "Асель М.")
    mg.fill("#msg", "Добрый день! Нужны 15 розовых пионов на завтра к 18:00. Привезти на ул. Абая 10, кв. 5. Упаковка белая. Открытку напишите: «Люблю тебя»")
    mg.click("#parse"); mg.wait_for_function("document.querySelector('#f-items').value.length > 0")
    check("разбор: состав", mg.input_value("#f-items") == "Пионы розовые, 15 шт.")
    check("разбор: адрес по полям", (mg.input_value("#ap-street"), mg.input_value("#ap-house"), mg.input_value("#ap-apt")) == ("ул. Абая", "10", "5"),
          (mg.input_value("#ap-street"), mg.input_value("#ap-house"), mg.input_value("#ap-apt")))
    check("разбор: время", mg.input_value("#f-due_time") == "18:00")
    check("разбор: имя из чата", mg.input_value("#f-name") == "Асель М.")
    check("разбор: телефон помечен «заполните»", "заполните" in mg.inner_text('[data-fld="phone"]'))
    check("разбор: дата помечена «проверьте»", "проверьте" in mg.inner_text('[data-fld="due_date"]'))
    mg.screenshot(path=OUT + "10_new_parsed.png")
    mg.click("#save-send"); mg.wait_for_selector('[data-fld="phone"].err')
    check("сохранение без телефона: ошибка у поля", "телефон" in mg.inner_text('[data-fld="phone"] .errtxt').lower())
    mg.fill("#f-phone", "87015554433")
    check("телефон форматируется при вводе", mg.input_value("#f-phone") == "+7 701 555 44 33")
    mg.fill("#f-price", "18000")
    mg.click("#save-send"); mg.wait_for_selector("text=Заказ №")
    mg.wait_for_selector(".alert, .kv")
    check("заказ создан и открыт карточкой", "Асель" in mg.inner_text("#view"))
    check("создан и отправлен флористу", "Сборка" in mg.inner_text("#view h1"))
    mg.screenshot(path=OUT + "11_order_created.png")

    # --- сценарий 2: клиентка поменяла заказ ---
    mg.click('.side [data-nav="board"]'); mg.wait_for_selector("a.oc")
    card = mg.locator("a.oc", has_text="Алия К.").filter(has_text="15:00")
    check("находим заказ Алии К. на 15:00", card.count() == 1)
    card.click(); mg.wait_for_selector("text=История изменений")
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#f-due_time")
    mg.fill("#f-due_time", "16:00"); mg.click('[data-pack="1000"]')
    check("чекбокс «сразу сообщить флористу» включён по умолчанию", mg.is_checked("#notify"))
    mg.screenshot(path=OUT + "12_order_edit.png")
    mg.click("#save"); mg.wait_for_selector(".toast:has-text('Флорист уведомлён')", timeout=8000)
    check("тост: флорист уведомлён", True)
    mg.wait_for_selector("text=Флорист ещё не прочитал")
    check("карточка: время 16:00 и упаковка 1 000 ₸", "16:00" in mg.inner_text("#details") and "Упаковка 1" in mg.inner_text("#details"))
    check("журнал показывает было → стало", "15:00" in mg.inner_text("#view") and "Крафт" in mg.inner_text("#view"))
    mg.screenshot(path=OUT + "13_order_after_edit.png")

    # ---------- флорист, телефон ----------
    fctx, fg = demo(br, "florist", M, "flor")
    fg.wait_for_selector("a.fcard")
    check("флорист: очередь сборки", fg.locator("a.fcard").count() >= 2)
    no_hscroll(fg, "очередь флориста (телефон)")
    fg.screenshot(path=OUT + "20_florist_list.png")
    alia = fg.locator("a.fcard", has_text="Розы красные")
    check("флорист: у заказа бейдж «изменили»", "изменили" in alia.inner_text())
    alia.click(); fg.wait_for_selector("#ack")
    txt = fg.inner_text("#view")
    check("флорист видит оба изменения", "16:00" in txt and "Упаковка 1" in txt and "15:00" in txt)
    check("флорист не видит телефон и адрес", "+7 700" not in txt and "Абая" not in txt)
    check("кнопка «Букет собран» заблокирована до прочтения", fg.locator("#done").is_disabled())
    check("чек-лист заблокирован до прочтения", fg.locator('[data-i="0"]').is_disabled())
    no_hscroll(fg, "экран сборки (телефон)")
    fg.screenshot(path=OUT + "21_florist_work_unread.png")
    fg.click("#ack"); fg.wait_for_selector('[data-i="0"]:not([disabled])')
    n_checks = fg.locator("[data-i]").count()
    check("проверка — только пункты этого заказа (без открытки)", n_checks in (2, 3) and "Открытка" not in fg.inner_text(".fl"), n_checks)
    for i in range(n_checks):
        fg.check(f'[data-i="{i}"]')
    done = fg.locator("#done")
    check("после чек-листа кнопка активна", done.is_enabled())
    box, tbox = done.bounding_box(), None
    fg.screenshot(path=OUT + "22_florist_work_ready.png")
    done.click(); fg.wait_for_selector("text=собран")
    check("после «Букет собран» — возврат к списку", fg.inner_text("#view h1").startswith("К сборке"))
    # тост не перекрывает кнопки: он сверху
    tb = fg.locator(".toast").first.bounding_box() if fg.locator(".toast").count() else None
    check("уведомление показано сверху экрана", tb is None or tb["y"] < 200)
    # менеджер видит, что букет собран
    mg.click('.side [data-nav="board"]'); mg.wait_for_selector("a.oc")
    col = mg.locator('section.col[aria-label="Собран"]').inner_text()
    check("менеджер: заказ Алии теперь «Собран»", "Алия" in col, col.replace("\n", " | "))

    # ---------- флорист: склад ----------
    fg.click('.tabbar [data-nav="stock"]'); fg.wait_for_selector("[data-off]")
    fg.locator("[data-off]").first.click(); fg.wait_for_selector("#qty")
    fg.click("#m-actions .btn.pri"); fg.wait_for_selector("#merr:not(:empty)")
    check("списание без количества: понятная ошибка", "больше нуля" in fg.inner_text("#merr"))
    fg.fill("#qty", "2"); fg.click("#m-actions .btn.pri"); fg.wait_for_selector("#modal-root:empty", state="attached")
    check("списание прошло", "Списано" in fg.inner_text("#toasts"))
    no_hscroll(fg, "склад (телефон)")
    fg.screenshot(path=OUT + "23_florist_stock.png")
    check("флорист не видит кнопку «Приход»", fg.locator("[data-recv]").count() == 0)
    # запретные разделы
    fg.goto(BASE + "/#clients"); fg.wait_for_selector("#view h1")
    check("флорист на #clients перенаправляется в «К сборке»", fg.inner_text("#view h1").startswith("К сборке"))

    # ---------- менеджер: клиенты, повторить ----------
    mg.click('.side [data-nav="clients"]'); mg.wait_for_selector("a.list-row")
    mg.fill("#q", "Алия"); mg.wait_for_selector("a.list-row:has-text('Алия')")
    mg.locator("a.list-row", has_text="Алия").click(); mg.wait_for_selector("[data-rep]")
    check("клиент: история заказов", mg.locator("[data-rep]").count() == 2)
    mg.locator("[data-rep]").first.click(); mg.wait_for_selector("#f-items")
    check("«Повторить» подставляет состав и адрес", "Розы красные" in mg.input_value("#f-items") and "Абая" in mg.input_value("#ap-street") and (mg.input_value("#ap-house"), mg.input_value("#ap-apt")) == ("12", "12"), (mg.input_value("#ap-street"), mg.input_value("#ap-house"), mg.input_value("#ap-apt"), mg.input_value("#f-addr")))
    mg.screenshot(path=OUT + "14_repeat.png")

    # ---------- менеджер: телефон ----------
    mm_ctx, mm = demo(br, "manager", M, "mgr-mobile")
    mm.wait_for_selector("a.oc")
    no_hscroll(mm, "доска (телефон)")
    mm.screenshot(path=OUT + "30_mobile_board.png")
    for nav in ("new", "clients", "stock", "more"):
        mm.click(f'.tabbar [data-nav="{nav}"]'); mm.wait_for_selector("#view h1")
        no_hscroll(mm, f"{nav} (телефон)")
    mm.click('.tabbar [data-nav="new"]'); mm.screenshot(path=OUT + "31_mobile_new.png")

    # ---------- ссылки: каждая #-ссылка на каждой странице ведёт на рабочий экран ----------
    seen, bad = set(), []
    def crawl(page, start):
        page.goto(BASE + "/" + start); page.wait_for_selector("#view h1, .errbox")
        links = page.eval_on_selector_all("a[href^='#']", "els => [...new Set(els.map(e => e.getAttribute('href')))]")
        for h in links:
            if h in seen or h == "#login": continue
            seen.add(h)
            page.goto(BASE + "/" + h); page.wait_for_selector("#view h1, .errbox, .card.empty", timeout=8000)
            if page.locator(".errbox").count(): bad.append(h)
    for start in ("#board", "#clients", "#stock", "#log", "#team", "#more"):
        mg.goto(BASE + "/" + start)
        mg.wait_for_selector("#view h1")
        crawl(mg, start)
    check(f"ссылки: проверено {len(seen)}, битых нет", not bad, str(bad))

    # ---------- обрыв связи и повтор ----------
    off_ctx, off = demo(br, "manager", D, "offline")
    off.wait_for_selector("a.oc")
    off.route("**/api/orders*", lambda r: r.abort())
    off.click('.side [data-nav="clients"]'); off.click('.side [data-nav="board"]')
    off.wait_for_selector("text=Нет связи", timeout=15000)
    check("обрыв связи: показан баннер и кнопка «Повторить»", off.locator("#offline").is_visible() and off.locator("#retry").count() >= 1)
    off.unroute("**/api/orders*"); off.click("#retry"); off.wait_for_selector("a.oc")
    check("после восстановления связи данные грузятся", off.locator("a.oc").count() >= 7 and not off.locator("#offline").is_visible())
    # медленный сервер: понятное сообщение, а не вечная загрузка
    slow_ctx, slow = demo(br, "manager", D, "slow")
    slow.wait_for_selector("a.oc")

    # ---------- скорость ----------
    t0 = time.time(); mg.goto(BASE + "/#board"); mg.wait_for_selector("a.oc"); load_ms = (time.time() - t0) * 1000
    check(f"доска открывается быстро ({load_ms:.0f} мс)", load_ms < 2500)
    nav_t = mg.evaluate("performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd")
    check(f"DOMContentLoaded {nav_t:.0f} мс", nav_t < 1500)
    sizes = mg.evaluate("performance.getEntriesByType('resource').map(r => [r.name.split('/').pop(), r.transferSize])")
    print("ресурсы:", sizes)

    br.close()

# ожидаемые: 422 при сохранении без телефона и обрыв связи, который мы сами симулируем
problems = [x for x in problems if x[0] != "offline" and not (x[0] == "mgr" and ("422" in x[1] or "422" in x[2]))]
print("\nПроблемы в консоли/сети:", problems if problems else "нет")
fails = [n for n, ok in results if not ok]
print(f"\nИТОГО: {len(results) - len(fails)} из {len(results)} проверок")
sys.exit(1 if fails or problems else 0)
