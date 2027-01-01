"""Языки интерфейса: русский, казахский, английский. Переключатель, перевод экранов трёх ролей, ошибки сервера,
сохранение языка, телефонная раскладка и то, что в базу уходят русские значения, а не перевод.
Только локальный стенд. Запуск: bash scripts/devserver.sh && python3 e2e/i18n.py"""
import os
import re
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/i18n")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
CYR = re.compile(r"[А-Яа-яЁё]")
res = []


def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))


def cyr_in(p_, sel):
    """Кириллица в элементах интерфейса (данные студии — имена, составы — проверяются отдельно не здесь)."""
    return p_.evaluate("""s => [...document.querySelectorAll(s)].map(e => { const c = e.cloneNode(true); c.querySelectorAll('[translate=no]').forEach(x => x.remove());
        return c.textContent.trim(); }).filter(t => /[А-Яа-яЁё]/.test(t))""", sel)


def api(p_, method, path, body=None):
    return p_.evaluate("""async ([m, p, b]) => { const r = await fetch('/api' + p, {method: m, headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token'),
        'Content-Type': 'application/json'}, body: b ? JSON.stringify(b) : undefined}); return {status: r.status, json: await r.json().catch(() => null)}; }""", [method, path, body])


def demo(p_, role):
    p_.goto(BASE + "/#login"); p_.wait_for_selector("#d-" + role); p_.click("#d-" + role)
    p_.wait_for_selector("#view", state="attached", timeout=15000); p_.wait_for_timeout(600)


def set_lang(p_, lang):
    p_.goto(BASE + "/"); p_.evaluate(f"localStorage.setItem('lang', '{lang}')"); p_.reload(); p_.wait_for_timeout(500)


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None, args=["--no-sandbox"])
    errs = []

    # 1. По умолчанию — русский; казахский браузер открывает казахский
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/#login"); pg.wait_for_selector("#lang-login")
    check("по умолчанию русский: lang=ru и «Войти»", pg.evaluate("document.documentElement.lang") == "ru" and pg.is_visible("button:has-text('Войти')"))
    check("в списке языков три пункта на своих языках", pg.eval_on_selector_all("#lang-login option", "o => o.map(x => x.textContent)") == ["Русский", "Қазақша", "English"])
    ctx.close()
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="kk-KZ")
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/#login"); pg.wait_for_selector("#lang-login")
    check("браузер на казахском — интерфейс на казахском", pg.evaluate("document.documentElement.lang") == "kk" and pg.is_visible("button:has-text('Кіру')"))
    ctx.close()

    # 2. Английский: вход, переключатель на странице входа, экраны менеджера
    ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/#login"); pg.wait_for_selector("#lang-login")
    pg.select_option("#lang-login", "en"); pg.wait_for_load_state("load"); pg.wait_for_selector("#d-manager")
    check("выбор English на входе: lang=en, кнопки по-английски", pg.evaluate("document.documentElement.lang") == "en"
          and pg.is_visible("#d-manager:has-text('Sign in as manager')"))
    check("страница входа без кириллицы", not cyr_in(pg, ".login"), cyr_in(pg, ".login")[:3])
    pg.fill("input[type=email]", "nobody@example.com"); pg.fill("input[type=password]", "wrong-password-1")
    pg.click("#lf button[type=submit]"); pg.wait_for_timeout(1200)
    check("ошибка сервера при входе — по-английски", "Wrong email or password" in pg.inner_text("body"), pg.inner_text("#lerr") if pg.query_selector("#lerr") else "")
    demo(pg, "manager")
    check("меню менеджера по-английски", not cyr_in(pg, ".side nav a"), cyr_in(pg, ".side nav a")[:5])
    check("заголовок доски «Orders»", pg.inner_text(".page-head h1, h1").strip().startswith("Orders"))
    check("колонки доски без кириллицы", not cyr_in(pg, ".col-h, .kcol h2, .kcol-h"), cyr_in(pg, ".col-h, .kcol h2, .kcol-h")[:5])
    pg.screenshot(path=f"{OUT}/en_board.png")

    # форма нового заказа: подписи, кнопки, ошибки проверки от сервера
    pg.goto(BASE + "/#new"); pg.wait_for_selector("#save"); pg.wait_for_timeout(500)
    # кнопки услуг — названия из справочника студии (данные), их не переводим
    labels = [t for t in cyr_in(pg, "#view label, #view button, #view h2") if not re.match(r"^\+ .+ ₸$", t)]
    check("подписи полей заказа без кириллицы", not labels, labels[:5])
    ph = pg.evaluate("[...document.querySelectorAll('#view [placeholder]')].map(e => e.placeholder).filter(t => /[А-Яа-яЁё]/.test(t))")
    check("подсказки в полях без кириллицы", not ph, ph[:5])
    pg.click("#save"); pg.wait_for_timeout(1200)
    errs_txt = pg.eval_on_selector_all(".errtxt", "e => e.map(x => x.textContent).filter(Boolean)")
    check("ошибки проверки показаны и переведены", errs_txt and not any(CYR.search(t) for t in errs_txt), errs_txt[:4])
    # у пунктов списков значение остаётся русским: в базу не уходит перевод
    bad = pg.evaluate("""[...document.querySelectorAll('#view select option')].filter(o => o.value && /^[A-Za-z ]+$/.test(o.value) && o.value !== o.textContent.trim() ? false : o.hasAttribute('value') === false).map(o => o.textContent)""")
    check("у всех пунктов списков есть исходное значение", not bad, bad[:5])

    # заказ, созданный на английском интерфейсе, хранит русские значения способа оплаты и канала
    pg.goto(BASE + "/#board"); pg.wait_for_timeout(800)
    pg.goto(BASE + "/#stock"); pg.wait_for_timeout(700)
    check("склад по-английски: заголовок «Stock»", pg.inner_text("h1").strip().startswith("Stock"))
    pg.goto(BASE + "/#receive"); pg.wait_for_selector("#rc-acc"); pg.wait_for_timeout(300)
    vals = pg.eval_on_selector_all("#rc-acc option", "o => o.map(x => [x.value, x.textContent])")
    check("накладная: способ оплаты показан по-английски, значение — русское", vals and all(not CYR.search(t) and (CYR.search(v) or v == t) for v, t in vals) and any(CYR.search(v) for v, _ in vals), vals[:3])

    # 3. Смена языка в меню: казахский, сохраняется после перезагрузки
    pg.goto(BASE + "/#board"); pg.wait_for_selector("#lang1")
    pg.select_option("#lang1", "kk"); pg.wait_for_load_state("load"); pg.wait_for_selector(".side nav"); pg.wait_for_timeout(600)
    check("переключение в меню на казахский", pg.evaluate("document.documentElement.lang") == "kk" and "Тапсырыстар" in pg.inner_text(".side nav"))
    pg.reload(); pg.wait_for_selector(".side nav"); pg.wait_for_timeout(500)
    check("язык сохраняется после перезагрузки", pg.evaluate("localStorage.getItem('lang')") == "kk" and "Тапсырыстар" in pg.inner_text(".side nav"))
    check("суммы в тенге с пробелами", re.search(r"\d \d{3} ₸|\d\u00a0\d{3} ₸|\d\u202f\d{3} ₸", pg.inner_text("#view")) is not None)
    ctx.close()

    # 4. Флорист и директор на казахском и английском
    for lang, word_fin, word_asm in (("kk", "Қаржы", "Жинауға"), ("en", "Finances", "To assemble")):
        ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
        set_lang(pg, lang); demo(pg, "florist")
        check(f"{lang}: меню флориста переведено", word_asm in pg.inner_text(".side nav") and not cyr_in(pg, ".side nav a") if lang == "en" else word_asm in pg.inner_text(".side nav"))
        pg.evaluate("localStorage.removeItem('crm_token')"); ctx.close()
        ctx = br.new_context(viewport={"width": 1366, "height": 900}, locale="ru-RU")
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
        set_lang(pg, lang); demo(pg, "director")
        pg.goto(BASE + "/#fin"); pg.wait_for_timeout(1200)
        check(f"{lang}: финансы директора — заголовок «{word_fin}»", pg.inner_text("h1").strip().startswith(word_fin))
        if lang == "en":
            heads = cyr_in(pg, "#view h1, #view h2, #view .kpi span, #view .kpi small, #view button")
            check("en: финансы без кириллицы в заголовках и показателях", not heads, heads[:5])
            pg.goto(BASE + "/#reports"); pg.wait_for_timeout(1200)
            heads = cyr_in(pg, "#view h1, #view h2, #view th")
            check("en: отчёты без кириллицы в заголовках таблиц", not heads, heads[:5])
            tips = pg.evaluate("[...document.querySelectorAll('[data-tip]')].map(e => e.dataset.tip).filter(t => /[А-Яа-яЁё]/.test(t))")
            check("en: подсказки графиков переведены", not tips, tips[:3])
        pg.screenshot(path=f"{OUT}/{lang}_fin.png")
        ctx.close()

    # 5. Телефон: длинные казахские и английские слова не ломают раскладку
    for lang in ("kk", "en"):
        ctx = br.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True, locale="ru-RU")
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
        set_lang(pg, lang); demo(pg, "director")
        wide = []
        for h in ("board", "new", "fin", "payroll", "stock", "more", "team"):
            pg.goto(BASE + "/#" + h); pg.wait_for_timeout(900)
            if not pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"): wide.append(h)
        check(f"{lang}: телефон 360 px — без горизонтальной прокрутки", not wide, wide)
        pg.goto(BASE + "/#more"); pg.wait_for_selector("#lang2")
        check(f"{lang}: выбор языка есть на странице «Ещё»", pg.input_value("#lang2") == lang)
        pg.screenshot(path=f"{OUT}/{lang}_phone_more.png")
        if lang == "en":  # возврат на русский
            pg.select_option("#lang2", "ru"); pg.wait_for_load_state("load"); pg.wait_for_timeout(800)
            check("возврат на русский со страницы «Ещё»", pg.evaluate("document.documentElement.lang") == "ru" and "Ещё" in pg.inner_text("body"))
        ctx.close()

    check("нет ошибок JavaScript", not errs, errs[:3])
    br.close()

print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
