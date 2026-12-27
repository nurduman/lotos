"""PRD-6 «Первые шаги новой студии»: чек-лист, шаблон склада, приглашение ссылкой, сброс и смена пароля.
Только локальный стенд (регистрирует студию). Запуск: bash scripts/devserver.sh && python3 e2e/first_steps.py"""
import os
import re
import sys
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/first_steps")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def api(p_, method, path, body=None):
    return p_.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u00a0", " ").replace("\u202f", " "))


def no_hscroll(p_):
    return p_.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def share_url(p_):
    p_.wait_for_selector("#sl-url")
    u = p_.input_value("#sl-url")
    p_.click("#m-actions button:has-text('Готово')")
    return u


os.makedirs(OUT, exist_ok=True)
tag = uuid.uuid4().hex[:6]
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errs = []
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
    d = ctx.new_page(); d.on("pageerror", lambda e: errs.append(str(e)))

    # 1) регистрация: первый экран — доска с чек-листом
    d.goto(BASE + "/#login"); d.evaluate("localStorage.clear()"); d.goto(BASE + f"/?r={tag}#login")
    d.click("#to-reg"); d.fill("#r-studio", f"Студия {tag}"); d.fill("#r-name", "Асель"); d.fill("#r-email", f"owner-{tag}@studio.kz"); d.fill("#r-pw", "owner-pass-1")
    d.click("#lf button[type=submit]"); d.wait_for_selector(".fsteps")
    check("новая студия: директор попадает на доску", d.evaluate("location.hash") == "#board")
    fs = norm(d.inner_text(".fsteps"))
    check("чек-лист: 0 из 5, пять шагов", "0 из 5" in fs and d.locator(".fs-list li").count() == 5, fs)
    check("шаги — ссылки, доступны с клавиатуры", d.locator(".fs-list li a").count() == 5)
    d.screenshot(path=f"{OUT}/board_fsteps.png")

    # 2) склад из шаблона
    d.click(".fs-list li[data-step=stock] a"); d.wait_for_selector("[data-tpl]")
    d.click("[data-tpl]"); d.wait_for_selector(".tpl-grid")
    check("шаблон: 30 позиций, отмечены", d.locator(".tpl-i input:checked").count() == 30, d.locator(".tpl-i").count())
    d.click("#tpl-none"); d.locator(".tpl-i", has_text="Гвоздика").locator("input").check(); d.locator(".tpl-i", has_text="Пион").locator("input").check()
    check("счётчик отмеченных", "Отмечено: 2" in d.inner_text("#tpl-n"))
    d.screenshot(path=f"{OUT}/template.png")
    d.click("#m-actions .btn.pri"); d.wait_for_selector(".toast:has-text('добавлено: 2')")
    d.wait_for_selector(".st-qty")
    items = {i["name"]: i for i in api(d, "GET", "/stock")["json"]["items"]}
    check("на складе 2 позиции, с другими названиями, без цены", set(items) == {"Гвоздика", "Пион"} and items["Гвоздика"]["aliases"] == "диантус, carnation" and items["Гвоздика"]["price"] == 0)

    # 3) приглашение ссылкой
    d.goto(BASE + "/#team"); d.wait_for_selector("#inv-go")
    check("пароль вручную — свёрнут", not d.is_visible("#tf"))
    d.select_option("#inv-role", "florist"); d.click("#inv-go")
    d.wait_for_selector("#sl-url")
    check("окно ссылки: WhatsApp и копирование", d.locator("#m-actions button:has-text('WhatsApp')").count() == 1 and d.locator("#m-actions button:has-text('Скопировать')").count() == 1)
    d.screenshot(path=f"{OUT}/invite_modal.png")
    url = share_url(d)
    check("ссылка ведёт на #join", re.search(r"/#join/[A-Za-z0-9_-]{43}$", url), url)
    d.wait_for_selector("#invs .list-row")
    check("приглашение в списке «Ждут ответа»", "Флорист" in d.inner_text("#invs"))

    ctx2 = br.new_context(viewport={"width": 390, "height": 844}, locale="ru-RU", is_mobile=True, has_touch=True)
    f = ctx2.new_page(); f.on("pageerror", lambda e: errs.append(str(e)))
    f.goto(url); f.wait_for_selector("#jf")
    check("сотрудник видит студию и роль", f"Студия {tag}" in f.inner_text("h1") and "флорист" in f.inner_text(".lead"))
    check("телефон #join: без горизонтальной прокрутки", no_hscroll(f))
    f.screenshot(path=f"{OUT}/join_phone.png")
    f.click("#jf button[type=submit]"); f.wait_for_selector("#jf .fld.err")
    check("пустая форма — ошибки у полей", f.locator("#jf .fld.err").count() == 3)
    f.fill("#j-name", "Дана"); f.fill("#j-email", f"florist-{tag}@studio.kz"); f.fill("#j-pw", "florist-pass-1")
    f.click("#jf button[type=submit]"); f.wait_for_selector(".shell")
    check("вошла флористом, ссылка убрана из адреса", f.evaluate("location.hash") == "#assembly" and "join" not in f.url)
    f2 = ctx2.new_page(); f2.goto(url); f2.wait_for_selector("text=Ссылка не работает")
    check("повторно ссылка не работает", f2.locator("a[href='#login']").count() == 1); f2.close()

    d.goto(BASE + "/#board"); d.wait_for_selector(".fsteps")
    fs = norm(d.inner_text(".fsteps"))
    check("чек-лист отметил склад и сотрудника", "2 из 5" in fs and d.locator(".fs-list li.done").count() == 2, fs)

    # 4) сброс пароля директором
    d.goto(BASE + "/#team"); d.wait_for_selector("[data-reset]")
    d.click("[data-reset]"); rurl = share_url(d)
    check("ссылка сброса ведёт на #reset", "/#reset/" in rurl)
    ctx3 = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
    r3 = ctx3.new_page(); r3.on("pageerror", lambda e: errs.append(str(e)))
    r3.goto(rurl); r3.wait_for_selector("#jf")
    check("страница сброса: имя и почта сотрудника", "Дана" in r3.inner_text(".lead") and f"florist-{tag}@studio.kz" in r3.inner_text(".lead"))
    r3.fill("#j-pw", "florist-new-2"); r3.click("#jf button[type=submit]"); r3.wait_for_selector(".shell")
    check("новый пароль сохранён, вход выполнен", r3.evaluate("location.hash") == "#assembly")
    check("старый вход на телефоне закончился", api(f, "GET", "/me")["status"] == 401)

    # 5) смена своего пароля
    d.click("#pw1"); d.wait_for_selector("#pwf")
    d.fill("#pw-old", "wrong-pass"); d.fill("#pw-new", "owner-pass-2"); d.click("#m-actions .btn.pri")
    d.wait_for_selector("#pwf .fld.err[data-fld=old]")
    check("неверный текущий пароль — ошибка у поля", d.locator("#pwf .fld.err").count() == 1)
    d.fill("#pw-old", "owner-pass-1"); d.click("#m-actions .btn.pri"); d.wait_for_selector(".toast:has-text('Пароль изменён')")
    check("после смены пароля работа продолжается", api(d, "GET", "/me")["status"] == 200)

    # 6) битая ссылка
    b = ctx3.new_page(); b.goto(BASE + "/#join/" + "x" * 43); b.wait_for_selector("text=Ссылка не работает")
    check("неизвестная ссылка — понятное сообщение", "Попросите новую" in b.inner_text(".lead")); b.close()

    # 7) телефон: чек-лист на доске
    ph = ctx2.new_page(); ph.goto(BASE + "/#login"); ph.evaluate("localStorage.clear()")
    ph.goto(BASE + "/#login"); ph.fill("#l-email", f"owner-{tag}@studio.kz"); ph.fill("#l-pw", "owner-pass-2"); ph.click("#lf button[type=submit]")
    ph.wait_for_selector(".fsteps")
    check("телефон: чек-лист на доске без горизонтальной прокрутки", no_hscroll(ph))
    ph.screenshot(path=f"{OUT}/board_phone.png", full_page=True)

    # 8) скрыть чек-лист: дальше директор начинает с финансов
    d.goto(BASE + "/#board"); d.wait_for_selector("#fs-hide"); d.click("#fs-hide")
    d.wait_for_selector(".toast:has-text('Чек-лист скрыт')")
    check("чек-лист исчез", d.locator(".fsteps").count() == 0)
    d.goto(BASE + f"/?r2={tag}#login"); d.wait_for_selector(".shell")
    check("после скрытия директор начинает с «Обзора»", d.evaluate("location.hash") == "#fin")

    # 9) демо-студия: чек-листа нет, менять пароль нельзя
    dm = ctx3.new_page(); dm.goto(BASE + "/#login"); dm.evaluate("localStorage.clear()"); dm.goto(BASE + f"/?r3={tag}#login")
    dm.click("#d-director"); dm.wait_for_selector(".shell")
    dm.goto(BASE + "/#board"); dm.wait_for_selector("#cols, #list .empty")
    check("демо: чек-листа нет", dm.locator(".fsteps").count() == 0 and dm.evaluate("location.hash") == "#board")
    check("демо: сменить пароль нельзя", api(dm, "POST", "/me/password", {"old": "x", "new": "yyyyyyyy"})["status"] == 403)
    dm.goto(BASE + "/#team"); dm.wait_for_selector("text=В общей демо-студии")
    check("демо: приглашений и сброса паролей нет", dm.locator("#inv-go").count() == 0 and dm.locator("[data-reset]").count() == 0)

    check("нет ошибок на странице", not errs, errs)
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
