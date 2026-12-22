"""Браузерная проверка адреса по частям и подсказок 2GIS. Заглушка 2GIS поднимается здесь же на 127.0.0.1:8798.
Запуск: DGIS_API_URL=http://127.0.0.1:8798/3.0 DGIS_API_KEY=test-2gis-key bash scripts/devserver.sh && python3 e2e/address.py"""
import json
import os
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/address")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
MODE = {"m": "ok", "n": 0}
results = []


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        MODE["n"] += 1
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if MODE["m"] == "403":
            self.send_response(403); self.end_headers(); return
        if MODE["m"] == "slow":
            time.sleep(5)
        q = qs["q"][0].lower()
        items = []
        if "абая" in q:
            items = [{"type": "building", "name": f"Абая проспект, {n}", "full_name": f"Алматы, Абая проспект, {n}",
                      "address": {"components": [{"type": "street_number", "street": "Абая проспект", "number": n}]}} for n in ("10", "10/1", "44")]
        raw = json.dumps({"meta": {"code": 200}, "result": {"items": items}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(raw)


srv = ThreadingHTTPServer(("127.0.0.1", 8798), Stub)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def wait_text(page, sel, text, ms=8000):
    for _ in range(ms // 200):
        if page.query_selector(sel) and text in norm(page.inner_text(sel)):
            return True
        page.wait_for_timeout(200)
    return False


def wait_visible(page, sel, ms=6000):
    for _ in range(ms // 100):
        if page.is_visible(sel):
            return True
        page.wait_for_timeout(100)
    return False


def demo(page, role):
    page.goto(BASE + "/#login")
    page.evaluate("localStorage.clear()")
    page.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    page.wait_for_selector(f"#d-{role}"); page.click(f"#d-{role}"); page.wait_for_selector(".shell")


def base_fields(pg, name):
    pg.fill("#f-name", name); pg.fill("#f-phone", "+7 701 " + str(uuid.uuid4().int % 900 + 100) + " 11 22")
    pg.click("[data-day='1']"); pg.fill("#f-due_time", "14:00"); pg.fill("#f-items", "Букет из 15 роз")


errs = []
os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900})
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    mg.on("pageerror", lambda e: errs.append(str(e)))
    demo(mg, "manager")
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    check("адрес — по частям: город, тип, улица, дом, подъезд, этаж, квартира, домофон",
          all(mg.is_visible(f"#ap-{k}") for k in ("city", "kind", "street", "house", "entrance", "floor", "apt", "intercom")))
    check("город по умолчанию — город студии", mg.input_value("#ap-city") == "Алматы")
    mg.fill("#ap-street", "Аб")
    mg.wait_for_timeout(700)
    check("до 3 букв подсказок нет", not mg.is_visible("#ap-list"))
    t0 = time.time()
    mg.fill("#ap-street", "Абая")
    shown = wait_visible(mg, "#ap-list")
    check("после 3 букв — подсказки 2GIS быстро", shown and time.time() - t0 < 2.5, time.time() - t0)
    opts = mg.locator("#ap-list li").all_inner_texts()
    check("в подсказках — улица и дом", [norm(o) for o in opts][:2] == ["Абая проспект, 10", "Абая проспект, 10/1"], opts)
    check("поле — combobox с раскрытым списком", mg.get_attribute("#ap-street", "aria-expanded") == "true")
    mg.screenshot(path=f"{OUT}/suggest_desktop.png", full_page=False)
    mg.press("#ap-street", "ArrowDown"); mg.press("#ap-street", "ArrowDown")
    check("стрелки выбирают вариант", mg.get_attribute("#ap-street", "aria-activedescendant") == "ap-o1")
    mg.press("#ap-street", "Enter")
    check("выбор заполнил улицу и дом", (mg.input_value("#ap-street"), mg.input_value("#ap-house")) == ("Абая проспект", "10/1"))
    check("после выбора фокус — на подъезде", mg.evaluate("document.activeElement.id") == "ap-entrance")
    mg.fill("#ap-entrance", "2"); mg.fill("#ap-floor", "5"); mg.fill("#ap-apt", "12"); mg.fill("#ap-intercom", "12К")
    check("строка адреса собрана для проверки дублей", mg.input_value("#f-addr") == "Алматы, Абая проспект, 10/1, подъезд 2, этаж 5, кв. 12, домофон 12К",
          mg.input_value("#f-addr"))
    base_fields(mg, "Адрес Проверка")
    mg.screenshot(path=f"{OUT}/new_order_addr.png", full_page=True)
    mg.click("#save-send"); mg.wait_for_selector("#details", timeout=15000)
    det = norm(mg.inner_text("#details"))
    facts = [norm(f).replace("\n", " ") for f in mg.locator(".addr-facts span").all_inner_texts()]
    check("в заказе — улица и дом крупно, подъезд, этаж, квартира, домофон отдельно",
          "Абая проспект, 10/1" in norm(mg.inner_text(".addr-main")) and facts == ["Подъезд 2", "Этаж 5", "Квартира 12", "Домофон 12К"], (det[:300], facts))
    link = mg.get_attribute("#details a[href*='2gis.kz']", "href") or ""
    check("ссылка «на карте 2GIS» для курьера", link.startswith("https://2gis.kz/almaty/search/"), link)
    oid = mg.url.split("/")[-1]
    # правка: части подставлены, меняем этаж
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#ap-floor")
    check("в правке части адреса подставлены", (mg.input_value("#ap-street"), mg.input_value("#ap-apt"), mg.input_value("#ap-intercom")) == ("Абая проспект", "12", "12К"))
    mg.fill("#ap-floor", "7"); mg.click("#save")
    check("правка этажа сохранилась и попала в историю", wait_text(mg, ".addr-facts", "7") and wait_text(mg, ".tl", "Адрес"))

    # история студии: «уже возили» с квартирой
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    n0 = MODE["n"]
    mg.fill("#ap-street", "абая 10/1")
    wait_visible(mg, "#ap-list")
    first = norm(mg.locator("#ap-list li").first.inner_text())
    check("первой — адрес из прошлых заказов студии, с квартирой", "уже возили" in first and "кв. 12" in first, first)
    mg.locator("#ap-list li").first.click()
    check("выбор из истории заполнил квартиру, подъезд и домофон",
          (mg.input_value("#ap-apt"), mg.input_value("#ap-entrance"), mg.input_value("#ap-intercom")) == ("12", "2", "12К"))

    # тип здания
    mg.select_option("#ap-kind", "house")
    check("частный дом: подъезд, этаж и квартира скрыты", not mg.is_visible("#ap-entrance") and not mg.is_visible("#ap-apt"))
    check("частный дом: в строке нет квартиры", "кв." not in mg.input_value("#f-addr") and "частный дом" in mg.input_value("#f-addr"))
    mg.select_option("#ap-kind", "office")
    check("офис: поле называется «Офис»", mg.inner_text("label[for=ap-apt]") == "Офис" and "офис 12" in mg.input_value("#f-addr"))

    # ошибки по частям
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    base_fields(mg, "Без Дома")
    mg.fill("#ap-street", "Тестовая"); mg.press("#ap-street", "Escape")
    mg.click("#save")
    check("без дома — ошибка у поля «Дом»", wait_text(mg, '[data-fld="addr_house"]', "Укажите номер дома"))
    check("фокус на поле «Дом»", mg.evaluate("document.activeElement.id") == "ap-house")
    mg.fill("#ap-street", ""); mg.click("#save")
    check("пустой адрес — ошибка у блока адреса", wait_text(mg, '[data-fld="addr"]', "Укажите адрес доставки"))

    # разбор переписки раскладывает адрес по полям
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    mg.click("#sample"); wait_text(mg, '[data-tag="addr"]', "из чата")
    check("разбор переписки: улица, дом и квартира по полям",
          (mg.input_value("#ap-street"), mg.input_value("#ap-house"), mg.input_value("#ap-apt")) == ("ул. Абая", "10", "5"),
          (mg.input_value("#ap-street"), mg.input_value("#ap-house"), mg.input_value("#ap-apt")))
    check("метка «из чата» у адреса", "из чата" in mg.inner_text('[data-tag="addr"]'))

    # 2GIS отказал / не отвечает — форма работает, понятное сообщение, ответ быстрый
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    MODE["m"] = "403"; mg.fill("#ap-street", "Сейфуллина")
    check("ключ 2GIS отклонён — понятная подсказка", wait_text(mg, "#ap-hint", "Ключ 2GIS не подходит"), mg.inner_text("#ap-hint"))
    MODE["m"] = "slow"; t0 = time.time(); mg.fill("#ap-street", "Жандосова")
    ok = wait_text(mg, "#ap-hint", "не ответил", 6000)
    check("2GIS не отвечает — через ~3 с подсказка «введите вручную»", ok and time.time() - t0 < 4.5, (mg.inner_text("#ap-hint"), time.time() - t0))
    MODE["m"] = "ok"
    mg.fill("#ap-house", "55"); base_fields(mg, "Без Подсказок")
    mg.click("#save"); mg.wait_for_selector("#details", timeout=15000)
    check("заказ сохраняется и без подсказок", "Жандосова, 55" in norm(mg.inner_text("#details")))

    # самовывоз и старый заказ (адрес одной строкой)
    mg.goto(BASE + f"/?n={uuid.uuid4().hex[:4]}#new"); mg.wait_for_selector("#ap-street")
    mg.click('[data-seg="delivery"] [data-val="pickup"]')
    check("самовывоз прячет адрес", not mg.is_visible("#ap-street"))
    mg.goto(BASE + "/#board"); mg.wait_for_selector("#list")
    legacy = mg.evaluate("""async () => { const r = await fetch('/api/orders?date=all', {headers: {Authorization: 'Bearer ' + localStorage.getItem('crm_token')}}).then(r => r.json());
        const o = r.orders.find(o => o.addr && !Object.keys(o.addr_parts || {}).length && ['new','assembling'].includes(o.status)); return o && [o.id, o.addr]; }""")
    if legacy:
        mg.goto(BASE + f"/#order/{legacy[0]}"); mg.wait_for_selector("#details")
        mg.click('[data-act="edit"]'); mg.wait_for_selector("#ap-street")
        check("старый адрес разложен по полям с подсказкой «проверьте»", mg.input_value("#ap-street") != "" and "проверьте" in mg.inner_text("#ap-hint"),
              (legacy[1], mg.input_value("#ap-street"), mg.input_value("#ap-house")))
        mg.click("#save")
        check("старый заказ без правок — «Изменений нет»", wait_text(mg, ".toast", "Изменений нет", 4000))
    else:
        check("нашёлся старый заказ для проверки", False)

    # телефон
    ph = b.new_page(**p.devices["iPhone 13"])
    ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager")
    ph.goto(BASE + "/#new"); ph.wait_for_selector("#ap-street")
    ph.locator("#ap-street").scroll_into_view_if_needed()
    ph.fill("#ap-street", "Абая"); wait_visible(ph, "#ap-list")
    ov = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: без горизонтальной прокрутки", ov <= 0, ov)
    hs = [ph.locator(f"#ap-{k}").bounding_box()["height"] for k in ("street", "house", "apt", "intercom")]
    li = ph.locator("#ap-list li").first.bounding_box()["height"]
    check("телефон: поля и варианты не меньше 44 px", min(hs) >= 44 and li >= 44, (hs, li))
    ph.screenshot(path=f"{OUT}/suggest_mobile.png")
    ph.locator("#ap-list li").first.tap()
    check("телефон: касание выбирает вариант", ph.input_value("#ap-house") in ("10", "10/1") and ph.input_value("#ap-street") == "Абая проспект", ph.input_value("#ap-house"))

    # флорист не видит адрес
    fl = b.new_page(**p.devices["iPhone 13"])
    demo(fl, "florist")
    fl.goto(BASE + f"/#work/{oid}"); fl.wait_for_selector("#view")
    fl.wait_for_timeout(800)
    check("флорист не видит адрес", "Абая" not in fl.inner_text("#view"))

    # директор демо: город — только для чтения
    dr = b.new_page(viewport={"width": 1366, "height": 900})
    demo(dr, "director")
    dr.goto(BASE + "/#channels"); dr.wait_for_selector("#city")
    check("директор видит город студии (в демо — только чтение)", dr.is_disabled("#city"))
    dr.screenshot(path=f"{OUT}/channels_city.png", full_page=True)

    bad = [e for e in errs if "422" not in e]
    check("нет ошибок в консоли", not bad, bad[:5])
    b.close()

print(f"\nИТОГО: {sum(results)} из {len(results)} проверок")
sys.exit(0 if all(results) else 1)
