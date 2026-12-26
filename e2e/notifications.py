"""Уведомления и «Что нового»: счётчик в меню, лента чужих действий, фильтры, отметка прочитанного, телефон, роли.
Запуск: bash scripts/devserver.sh && python3 e2e/notifications.py"""
import os
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/notifications")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")


def api(pg, method, path, body=None):
    return pg.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def badge(pg, where=".side"):
    el = pg.locator(f'{where} [data-count="notify"]')
    return "" if "hide" in (el.get_attribute("class") or "") else norm(el.inner_text())


os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1440, "height": 900})
    mg.on("pageerror", lambda e: errs.append(str(e)))
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "403" not in m.text else None)
    demo(mg, "manager"); mg.wait_for_selector("#cols"); mg.wait_for_timeout(800)
    check("в меню вместо «Журнал» — «Уведомления»", mg.locator('.side [data-nav="notify"]').count() == 1 and mg.locator('.side [data-nav="log"]').count() == 0)
    check("демо-история уже прочитана: есть только отметка обновления", badge(mg) == "•", badge(mg))

    # флорист на телефоне: вопрос по заказу и сборка
    fl = b.new_page(**p.devices["iPhone 13"]); fl.on("pageerror", lambda e: errs.append(str(e)))
    demo(fl, "florist")
    check("у флориста нет колокольчика", fl.locator(".mob-bell").count() == 0)
    check("флорист не открывает ленту менеджера", api(fl, "GET", "/notifications")["status"] == 403)
    orders = api(fl, "GET", "/orders?florist=1")["json"]["orders"]
    q = next(o for o in orders if o["status"] == "assembling")
    check("флорист задал вопрос", api(fl, "POST", f"/orders/{q['id']}/question", {"text": "Нет пионов — заменить на розы?"})["status"] == 200)

    # директор провёл приход
    dr = b.new_page(viewport={"width": 1280, "height": 800}); demo(dr, "director")
    items = api(dr, "GET", "/stock")["json"]["items"]
    rose = next(i for i in items if i["name"].startswith("Розы красные"))
    r = api(dr, "POST", "/stock/receive-batch", {"rows": [{"item_id": rose["id"], "qty": 25}], "reason": "Накладная 88"})
    check("директор провёл приход", r["status"] == 200, r)

    mg.reload(); mg.wait_for_selector("#cols"); mg.wait_for_timeout(1000)
    check("счётчик: 2 непрочитанных (вопрос и приход)", badge(mg) == "2", badge(mg))
    mg.click('.side [data-nav="notify"]'); mg.wait_for_selector(".n-list")
    first = norm(mg.locator(".n-it").nth(0).inner_text()) + " | " + norm(mg.locator(".n-it").nth(1).inner_text())
    check("в ленте: приход с позициями и вопрос флориста с текстом",
          "Приход на склад: Накладная 88" in first and "Розы красные +25 шт" in first and f"Вопрос флориста по заказу №{q['number']}" in first and "Нет пионов" in first, first)
    check("новые подсвечены", mg.locator(".n-it.unread").count() == 2)
    check("свои действия не показаны", "Айгерим" not in norm(mg.inner_text(".n-list")))
    check("события сгруппированы по дням", mg.locator(".n-dh").first.inner_text().strip().lower() == "сегодня")
    mg.wait_for_timeout(800)
    check("после открытия счётчик сброшен, остаётся отметка обновления", badge(mg) == "•", badge(mg))
    mg.screenshot(path=f"{OUT}/feed.png")
    mg.click("#ncat [data-cat=stock]"); mg.wait_for_selector(".n-list")
    check("фильтр «Склад»: только склад", all("c-stock" in (c or "") for c in [x.get_attribute("class") for x in mg.locator(".n-it").all()]))
    mg.click("#ncat [data-cat=florist]"); mg.wait_for_selector(".n-list")
    check("фильтр «Флористы»: вопрос флориста виден", "Нет пионов" in mg.inner_text(".n-list"))
    mg.locator(".n-it", has_text="Нет пионов").locator("a").first.click(); mg.wait_for_selector("#details")
    check("из уведомления — в заказ", f"№{q['number']}" in mg.inner_text("h1"))
    mg.goto(BASE + "/#notify"); mg.wait_for_selector("#ncat")
    mg.click("#ncat [data-cat=new]"); mg.wait_for_selector(".rel")
    check("«Что нового»: список обновлений, последнее сверху", mg.locator(".rel").count() >= 3 and "Накладная с ценами, акт списания и резерв" in mg.locator(".rel h2").first.inner_text() and "Уведомления" in mg.inner_text("#view"))
    mg.wait_for_timeout(800)
    check("после просмотра — колокольчик чистый", badge(mg) == "", badge(mg))
    mg.screenshot(path=f"{OUT}/whatsnew.png")
    mg.click("#ncat [data-cat=all]"); mg.wait_for_selector(".n-list")
    check("баннера об обновлении больше нет", mg.locator("#n-rel").count() == 0)
    mg.click("a.n-more"); mg.wait_for_selector(".tl")
    check("ссылка на полный журнал работает, меню подсвечивает «Уведомления»",
          "Журнал" in mg.inner_text("h1") and "on" in (mg.locator('.side [data-nav="notify"]').get_attribute("class") or ""))

    # новое событие приходит без перезагрузки (счётчик опрашивается сам)
    api(fl, "POST", f"/orders/{q['id']}/question", {"text": "И ленту красную?"})
    mg.goto(BASE + "/#board"); mg.wait_for_selector("#cols")
    mg.evaluate("refreshNotif()"); mg.wait_for_timeout(800)
    check("новое событие — счётчик 1", badge(mg) == "1", badge(mg))

    # телефон директора: колокольчик в шапке, без горизонтальной прокрутки
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "director"); ph.wait_for_timeout(1200)
    check("телефон: колокольчик со счётчиком в шапке", ph.locator(".mob-bell").is_visible() and badge(ph, ".mobbar") not in ("",), badge(ph, ".mobbar"))
    bb = ph.locator(".mob-bell").bounding_box()
    check("телефон: колокольчик не меньше 44 px", bb["width"] >= 44 and bb["height"] >= 44, bb)
    ph.click(".mob-bell"); ph.wait_for_selector(".n-list")
    w = ph.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("телефон: лента без горизонтальной прокрутки", w[0] <= w[1], w)
    ph.screenshot(path=f"{OUT}/phone.png")
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
