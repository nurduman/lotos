"""Симуляция 12 «обычных людей» в настоящем Chrome.
Каждый персонаж проходит сценарии со своим устройством, опытом, терпением и привычками (опечатки, двойные тапы,
плохая сеть, пропуск подсказок). Скрипт ничего не «оценивает» сам, а записывает наблюдаемые факты:
время шагов, ошибки, застревания, исправления вручную, итоговую правильность данных.
Запуск: python3 e2e/personas.py [адрес] [выходной.json]
"""
import os
import json, random, re, sys, time, multiprocessing as mp
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = sys.argv[2] if len(sys.argv) > 2 else "/home/claude/lotos/e2e/personas_result.json"

BASE_MSG = "Добрый день! Нужны 15 розовых пионов на завтра к 18:00. Привезти на ул. Абая 10, кв. 5. Упаковка белая. Открытку напишите: «Люблю тебя»"
MSGS = {
    "base": BASE_MSG,
    "raw": "добрый день, нужны 15 розовых пиона на завтра к 18.00 привезти на абая 10 кв 5 упаковка белая открытка люблю тебя",
    "lines": "Здравствуйте 🌸\nПионы 15 шт розовые\nЗавтра 18:00\nАбая 10 кв 5\nНомер 8 707 555 11 22\nОткрытка: Люблю тебя\nУпаковка белая",
    "evening": "15 пионов розовых завтра к 6 вечера, Абая 10 кв 5, белая упаковка, открытка Люблю тебя",
}

M = {"width": 390, "height": 844}
D = {"width": 1366, "height": 850}

# role: manager | florist; tech 1..5; patience = сколько секунд готов ждать элемент; net: None | slow3g
P = [
    dict(id=1, name="Айгуль", age=34, job="владелица цветочного магазина", role="manager", dev="desktop", tech=3, patience=10, msg="base", phone="87015550101", notes="спокойная, читает подсказки"),
    dict(id=2, name="Марат", age=41, job="менеджер, пришёл из такси-диспетчерской", role="manager", dev="desktop", tech=1, patience=4, msg="lines", phone="8 707 555 11 22", skip_parse=True, notes="не читает подсказки, торопится, вбивает всё руками"),
    dict(id=3, name="Динара", age=23, job="администратор", role="manager", dev="mobile", tech=5, patience=6, msg="base", phone="+7 (705) 555-02-03", notes="быстро, мало читает"),
    dict(id=4, name="Гульмира", age=52, job="флорист со стажем 20 лет", role="florist", dev="mobile", tech=1, patience=8, premature_done=True, notes="сначала жмёт «Букет собран», не прочитав изменения"),
    dict(id=5, name="Ерлан", age=29, job="менеджер сети из 3 точек", role="manager", dev="desktop", tech=5, patience=8, msg="base", phone="77015550505", uncheck_notify=True, notes="критичный, пробует граничные случаи"),
    dict(id=6, name="Асем", age=27, job="флорист", role="florist", dev="mobile", tech=3, patience=15, net="slow3g", notes="плохой мобильный интернет в подсобке"),
    dict(id=7, name="Бауыржан", age=38, job="владелец, сам иногда принимает заказы", role="manager", dev="mobile", tech=3, patience=4, msg="base", phone="87015550707", save_first=True, notes="нетерпелив: жмёт «Сохранить» сразу, не заполнив телефон"),
    dict(id=8, name="Салтанат", age=31, job="менеджер онлайн-студии", role="manager", dev="desktop", tech=5, patience=6, msg="base", phone="87025550808", reload_mid=True, notes="много вкладок, обновляет страницу, пользуется Enter"),
    dict(id=9, name="Тимур", age=45, job="флорист", role="florist", dev="desktop", tech=2, patience=6, notes="не любит компьютер, ищет телефон клиента"),
    dict(id=10, name="Жанар", age=26, job="менеджер", role="manager", dev="mobile", tech=3, patience=12, net="slow3g", msg="raw", phone="87015551010", notes="плохой интернет, пересылает сообщения как есть"),
    dict(id=11, name="Олжас", age=36, job="менеджер", role="manager", dev="mobile", tech=1, patience=4, msg="evening", phone="87075551111", double_tap=True, notes="двойные тапы, пишет «к 6 вечера»"),
    dict(id=12, name="Меруерт", age=30, job="флорист", role="florist", dev="mobile", tech=5, patience=6, notes="быстро, проверяет, что все видно"),
]


class Sim:
    def __init__(self, p, page, ctx):
        self.p, self.page, self.ctx = p, page, ctx
        self.rng = random.Random(p["id"] * 7919)
        self.events, self.t0 = [], time.time()
        self.clicks = 0
        self.mobile = p["dev"] == "mobile"
        self.wait = p["patience"] * 1000
        page.set_default_timeout(self.wait)
        page.on("console", lambda m: self.log("console", m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.log("jserror", str(e)[:160]))
        page.on("response", lambda r: self.log("http", f"{r.status} {r.url.split('/api')[-1][:60]}") if r.status >= 500 else None)

    def log(self, kind, note, scen=None, ms=None):
        self.events.append(dict(kind=kind, scen=scen or getattr(self, "scen", None), note=note, ms=ms, t=round(time.time() - self.t0, 1)))

    def think(self, lo=0.15, hi=0.5):  # короткая пауза «человека» (масштабирована, чтобы тест шёл быстро)
        time.sleep(self.rng.uniform(lo, hi) * (1.6 if self.p["tech"] <= 2 else 1))

    def click(self, sel, **kw):
        self.clicks += 1
        self.page.click(sel, **kw)

    def toasts(self):
        try:
            return self.page.inner_text("#toasts").strip().replace("\n", " | ")
        except Exception:
            return ""

    def tap_size(self, sel, label):
        try:
            b = self.page.locator(sel).first.bounding_box()
            if b and self.mobile and (b["height"] < 40 or b["width"] < 40):
                self.log("friction", f"мелкая зона нажатия: {label} {b['width']:.0f}×{b['height']:.0f}px")
        except Exception:
            pass

    def nav(self, name):
        sel = f'.tabbar [data-nav="{name}"]' if self.mobile else f'.side [data-nav="{name}"]'
        if self.page.locator(sel).count() == 0:
            self.log("friction", f"раздел «{name}» нет в нижнем меню, надо искать в «Ещё»")
            self.click('.tabbar [data-nav="more"]'); self.page.wait_for_selector("#view h1"); return
        self.click(sel)

    def token(self):
        return self.page.evaluate("localStorage.getItem('crm_token')")

    def api(self, path):
        return self.page.evaluate("""async ([p, t]) => { const r = await fetch('/api' + p, {headers: {Authorization: 'Bearer ' + t}}); return await r.json(); }""", [path, self.token()])

    def timed(self, scen, label, fn):
        t = time.time()
        try:
            r = fn()
            ms = int((time.time() - t) * 1000)
            self.log("step", label, scen, ms)
            return r
        except PWTimeout:
            self.log("stuck", f"не дождался: {label} (> {self.p['patience']} с)", scen, int((time.time() - t) * 1000))
            raise


def login(s, role):
    s.page.goto(BASE, wait_until="domcontentloaded")
    s.timed("вход", "открыть сайт и увидеть кнопки входа", lambda: s.page.wait_for_selector(f"#d-{role}"))
    s.tap_size(f"#d-{role}", "кнопка входа")
    s.think(); s.click(f"#d-{role}")
    s.timed("вход", "попасть на главный экран", lambda: s.page.wait_for_selector("a.oc, a.fcard, .empty"))


def scenario1(s):
    p, pg = s.p, s.page
    s.scen = "С1 заказ из чата"
    t0 = time.time()
    s.nav("new"); pg.wait_for_selector("#msg")
    s.tap_size("#parse", "кнопка «Разобрать сообщение»")
    if p["id"] != 2: pg.fill("#client", "Асель М."); s.think()
    pg.fill("#msg", MSGS[p["msg"]]); s.think()
    if p.get("save_first"):
        s.click("#save-send")  # нетерпеливый: сохраняет, ничего не разобрав
        try:
            pg.wait_for_selector(".fld.err, .toast", timeout=3000)
            s.log("friction", "нажал «Сохранить и отправить» сразу, получил: " + (s.toasts() or "ошибки у полей") + "; не понял, что сначала нужно «Разобрать сообщение»")
        except PWTimeout:
            s.log("fail", "после раннего «Сохранить» нет никакой реакции")
    if p.get("skip_parse"):
        s.log("friction", "не заметил кнопку «Разобрать сообщение», заполняет карточку руками")
        pg.fill("#f-name", "Асель М."); pg.fill("#f-items", "Пионы розовые, 15 шт."); pg.fill("#ap-street", "Абая"); pg.fill("#ap-house", "10"); pg.fill("#ap-apt", "5")
        s.click('[data-day="1"]'); pg.fill("#f-due_time", "18:00"); pg.fill("#f-pack", "Белая"); pg.fill("#f-card", "Люблю тебя")
    else:
        s.click("#parse")
        s.timed(s.scen, "разбор сообщения", lambda: pg.wait_for_function("document.querySelector('#f-items').value.length > 0 || document.querySelector('#f-due_time').value.length > 0"))
        s.think(0.4, 1.0)
        got = {k: pg.input_value(f"#f-{k}") for k in ("items", "addr", "due_time", "pack", "card", "name", "phone")}
        fixes = []
        if "пион" not in got["items"].lower(): fixes.append("состав"); pg.fill("#f-items", "Пионы розовые, 15 шт.")
        if "Абая" not in got["addr"]: fixes.append("адрес"); pg.fill("#ap-street", "ул. Абая"); pg.fill("#ap-house", "10"); pg.fill("#ap-apt", "5")
        if got["due_time"] != "18:00": fixes.append(f"время (разобрано «{got['due_time'] or 'пусто'}»)"); pg.fill("#f-due_time", "18:00")
        if "Бел" not in got["pack"]: fixes.append("упаковка"); pg.fill("#f-pack", "Белая")
        if "Люблю" not in got["card"]: fixes.append("открытка"); pg.fill("#f-card", "Люблю тебя")
        if not pg.locator('[data-day="1"].on, [data-day="1"][aria-pressed="true"]').count() and "завтра" not in MSGS[p["msg"]].lower():
            pass
        if fixes:
            s.log("friction", "разбор не распознал и пришлось править руками: " + ", ".join(fixes))
        else:
            s.log("ok", "разбор сообщения заполнил всё верно")
        tomorrow = pg.evaluate("document.querySelector('#f-due_date').value")
        exp = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 5 * 3600 + 86400))
        if tomorrow != exp:
            s.log("friction", f"дата после разбора {tomorrow or 'пусто'}, ожидалась завтра ({exp}); выбрал «Завтра» вручную"); s.click('[data-day="1"]')
    if p.get("reload_mid"):
        before = pg.input_value("#f-items")
        pg.reload(); pg.wait_for_selector("#msg"); s.think()
        after = pg.input_value("#msg") + pg.input_value("#f-items")
        if not after.strip():
            s.log("friction", "обновил страницу посреди заполнения и потерял всё введённое (форма не сохраняется)")
            pg.fill("#client", "Асель М."); pg.fill("#msg", MSGS[p["msg"]]); s.click("#parse")
            pg.wait_for_function("document.querySelector('#f-items').value.length > 0")
            if "пион" not in pg.input_value("#f-items").lower(): pg.fill("#f-items", "Пионы розовые, 15 шт.")
            if pg.input_value("#f-due_time") != "18:00": pg.fill("#f-due_time", "18:00")
            if "Абая" not in pg.input_value("#f-addr"): pg.fill("#ap-street", "ул. Абая"); pg.fill("#ap-house", "10"); pg.fill("#ap-apt", "5")
    if p["id"] not in (7,) or p.get("save_first"):
        pg.fill("#f-phone", p["phone"]); s.think()
    shown = pg.input_value("#f-phone")
    if not re.fullmatch(r"\+7 \d{3} \d{3} \d{2} \d{2}", shown):
        s.log("friction", f"телефон «{p['phone']}» отобразился как «{shown}»")
    if p["id"] == 5:  # критичный: пробует цену-мусор
        pg.fill("#f-price", "-5"); s.click("#save-send")
        try:
            pg.wait_for_selector(".fld.err, .toast", timeout=3000)
            s.log("ok" if "." in (pg.inner_text('[data-fld="price"]') + s.toasts()) else "friction", "отрицательная сумма: " + (pg.inner_text('[data-fld="price"]').replace("\n", " ") or s.toasts()))
        except PWTimeout:
            s.log("friction", "отрицательная сумма принята без ошибки")
        pg.fill("#f-price", "18000")
    else:
        pg.fill("#f-price", "18000")
    s.tap_size("#save-send", "кнопка «Сохранить и отправить флористу»")
    click_n = 2 if p.get("double_tap") else 1
    for _ in range(click_n):
        s.click("#save-send", no_wait_after=True) if _ == 0 else None
    if click_n == 2:
        try: pg.click("#save-send", timeout=300)
        except Exception: pass
    def wait_saved():
        pg.wait_for_selector('#view h1:has-text("Заказ №"), #m-actions')
        if pg.locator("#m-actions").count():
            body = pg.inner_text("#modal-root").replace("\n", " ")[:120]
            s.log("friction", "всплыло окно «Похожий заказ уже есть» (у всех тестировщиков одинаковые адрес и время): " + body)
            s.think(0.5, 1.2); pg.click("#m-actions .btn.pri")
            pg.wait_for_selector('#view h1:has-text("Заказ №")')
    s.timed(s.scen, "сохранение и открытие карточки", wait_saved)
    s.think(0.3, 0.7)
    oid = pg.url.split("/")[-1]
    s.order_id = oid
    d = s.api(f"/orders/{oid}")["order"]
    errs = []
    if d["due_time"] != "18:00": errs.append(f"время {d['due_time']}")
    if "Абая" not in d["addr"]: errs.append("адрес")
    if "пион" not in d["items"].lower(): errs.append("состав")
    if "Люблю" not in (d["card"] or ""): errs.append("открытка")
    if d["status"] != "assembling": errs.append(f"статус {d['status']}")
    s.log("ok" if not errs else "fail", "итоговые данные заказа верны" if not errs else "в заказе неверно: " + ", ".join(errs))
    if click_n == 2:
        n = len([o for o in s.api("/orders?date=all")["orders"] if o["name"] == "Асель М." and o["phone"].endswith(re.sub(r"\D", "", p["phone"])[-10:])])
        s.log("fail" if n > 1 else "ok", f"двойной тап по «Сохранить»: создано заказов {n}")
    s.log("scenario", "С1 завершён", s.scen, int((time.time() - t0) * 1000))


def scenario2(s):
    p, pg = s.p, s.page
    s.scen = "С2 клиент изменил заказ"
    t0 = time.time()
    if p["id"] == 8:  # Салтанат ищет через поиск
        s.nav("board"); pg.wait_for_selector("a.oc")
        pg.fill("input[type=search], input[placeholder^='Поиск']", "Абая"); s.think()
        n = pg.locator("a.oc").count()
        s.log("ok" if n else "friction", f"поиск по адресу «Абая»: найдено карточек {n}")
        pg.fill("input[type=search], input[placeholder^='Поиск']", "")
    pg.goto(f"{BASE}/#order/{s.order_id}")
    s.timed(s.scen, "открыть карточку заказа", lambda: pg.wait_for_selector('[data-act="edit"]'))
    s.tap_size('[data-act="edit"]', "кнопка «Изменить»")
    s.think(); s.click('[data-act="edit"]'); pg.wait_for_selector("#f-due_time")
    pg.fill("#f-due_time", "16:00"); pg.fill("#f-pack", "Белая" if True else "")
    pg.fill("#f-pack", "Белая")
    if p.get("uncheck_notify"):
        s.log("friction", "намеренно снял галочку «Сразу сообщить флористу», чтобы проверить, что будет")
        pg.uncheck("#notify")
    if p["id"] == 8:  # нажимает Назад в браузере посреди правки
        pg.go_back(); s.think(0.3, 0.6)
        s.log("friction", "нажал «Назад» в браузере посреди правки: ушёл со страницы без предупреждения, правка потеряна" if "order" not in pg.url else "после «Назад» остался на карточке")
        pg.goto(f"{BASE}/#order/{s.order_id}"); pg.wait_for_selector('[data-act="edit"]'); s.click('[data-act="edit"]'); pg.wait_for_selector("#f-due_time")
        pg.fill("#f-due_time", "16:00"); pg.fill("#f-pack", "Белая")
    s.tap_size("#save", "кнопка «Сохранить»")
    s.click("#save")
    s.timed(s.scen, "сохранение правки", lambda: pg.wait_for_selector(".toast:has-text('Сохранено'), .toast:has-text('Изменений нет')"))
    msg = s.toasts()
    if p.get("uncheck_notify"):
        try:
            pg.wait_for_selector("text=Флорист ещё не знает об изменениях", timeout=4000)
            s.log("ok", "видна плашка «Флорист ещё не знает об изменениях» с кнопкой отправки")
            s.click('[data-act="send"]'); pg.wait_for_selector(".toast:has-text('Флорист')"); s.log("ok", "отправил изменения отдельной кнопкой")
        except PWTimeout:
            s.log("fail", "после снятия галочки нет понятного напоминания, что флорист не уведомлён")
    d = s.api(f"/orders/{s.order_id}")
    o = d["order"]
    ok = o["due_time"] == "16:00" and o["pack"] == "Белая" and o["unread"]
    s.log("ok" if ok else "fail", "итог: время 16:00, упаковка Белая, флорист уведомлён" if ok else f"итог неверный: время {o['due_time']}, упаковка {o['pack']}, unread={o['unread']}")
    s.log("scenario", "С2 завершён", s.scen, int((time.time() - t0) * 1000))


def scenario3(s):
    p, pg = s.p, s.page
    s.scen = "С3 флорист собирает"
    t0 = time.time()
    # ждём, пока у кого-то появится изменённый заказ (менеджеры работают параллельно)
    pg.goto(BASE + "/#assembly"); pg.wait_for_selector("a.fcard")
    s.tap_size("a.fcard", "карточка заказа в очереди")
    changed = pg.locator("a.fcard", has_text="изменили")
    t = time.time()
    while changed.count() == 0 and time.time() - t < 20:
        time.sleep(1); pg.reload(); pg.wait_for_selector("a.fcard")
    if changed.count() == 0:
        s.log("fail", "в очереди нет заказов с пометкой «изменили»"); return
    s.log("ok", f"в очереди видны изменённые заказы: {changed.count()}")
    if p.get("looks_for_phone") or p["id"] == 9:
        s.log("friction", "ищет телефон клиента, чтобы позвонить уточнить; у флориста телефон скрыт (по замыслу), но он не понимает, к кому обращаться")
    changed.first.click()
    s.timed(s.scen, "открыть заказ к сборке", lambda: pg.wait_for_selector("#ack"))
    s.tap_size("#ack", "кнопка «Прочитал(а)»")
    txt = pg.inner_text("#view")
    s.log("ok" if ("16:00" in txt and "Белая" in txt) else "fail", "видит, что поменялось (было→стало)" if ("16:00" in txt and "Белая" in txt) else "не видит конкретных изменений")
    if p.get("premature_done"):
        dis = pg.locator("#done").is_disabled()
        if dis:
            pg.locator("#done").click(force=True, timeout=1000) if False else None
            hint = pg.inner_text("#view")
            s.log("friction", "пытался нажать «Букет собран» до прочтения: кнопка серая" + ("" if re.search(r"прочита|отметьте|сначала", hint, re.I) else ", а объяснения, почему серая, рядом нет"))
    s.think(0.4, 0.9); s.click("#ack")
    pg.wait_for_selector('[data-i="0"]:not([disabled])')
    for i in range(4):
        pg.check(f'[data-i="{i}"]'); s.think(0.1, 0.3)
    s.tap_size("#done", "кнопка «Букет собран»")
    s.click("#done")
    s.timed(s.scen, "«Букет собран» и возврат к списку", lambda: pg.wait_for_selector('#view h1:has-text("К сборке")'))
    s.log("scenario", "С3 завершён", s.scen, int((time.time() - t0) * 1000))
    # дополнительно: склад
    s.scen = "Доп. склад"
    s.nav("stock"); pg.wait_for_selector("[data-off]")
    pg.locator("[data-off]").first.click(); pg.wait_for_selector("#qty")
    pg.fill("#qty", "9999"); pg.click("#m-actions .btn.pri")
    try:
        pg.wait_for_selector("#merr:not(:empty)", timeout=max(3000, s.wait))
        msg = pg.inner_text("#merr").strip()
        s.log("ok" if "достаточно" in msg.lower() or "остат" in msg.lower() else "friction", "списание больше остатка: " + msg)
    except PWTimeout:
        s.log("fail", "списание 9999 принято без ошибки")


def run(p):
    out = dict(persona={k: v for k, v in p.items()}, events=[], clicks=0)
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
            ctx = br.new_context(viewport=M if p["dev"] == "mobile" else D, locale="ru-RU", timezone_id="Asia/Almaty",
                                 has_touch=p["dev"] == "mobile", is_mobile=p["dev"] == "mobile")
            page = ctx.new_page()
            if p.get("net") == "slow3g":
                cdp = ctx.new_cdp_session(page)
                cdp.send("Network.enable")
                cdp.send("Network.emulateNetworkConditions", dict(offline=False, latency=400, downloadThroughput=50 * 1024, uploadThroughput=20 * 1024))
            s = Sim(p, page, ctx)
            try:
                s.scen = "вход"
                login(s, p["role"])
                w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
                if w[0] > w[1] + 1: s.log("fail", f"горизонтальная прокрутка на главном экране {w}")
                if p["role"] == "manager":
                    scenario1(s); scenario2(s)
                else:
                    scenario3(s)
            except Exception as e:
                s.log("fail", "сценарий прерван: " + type(e).__name__ + " " + str(e).split("\n")[0][:140])
                try: page.screenshot(path=f"/home/claude/lotos/e2e/shots/persona_{p['id']}_fail.png")
                except Exception: pass
            out["events"], out["clicks"] = s.events, s.clicks
            br.close()
    except Exception as e:
        out["events"].append(dict(kind="fail", scen="запуск", note=str(e)[:200], ms=None, t=0))
    return out


if __name__ == "__main__":
    mgr = [p for p in P if p["role"] == "manager"]
    flo = [p for p in P if p["role"] == "florist"]
    res = []
    with mp.Pool(2) as pool:
        # менеджеры работают одновременно (общая база), затем флористы
        res += pool.map(run, mgr, chunksize=1)
        res += pool.map(run, flo, chunksize=1)
    res.sort(key=lambda r: r["persona"]["id"])
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in res:
        pe = r["persona"]
        k = {}
        for e in r["events"]: k[e["kind"]] = k.get(e["kind"], 0) + 1
        print(f"{pe['id']:>2} {pe['name']:<9} {pe['role']:<8} {pe['dev']:<8} {k}")
