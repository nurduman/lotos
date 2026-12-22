"""Браузерная проверка: вопросы флориста, ответы менеджера, WhatsApp, «через N мин», кнопка сборки."""
import os
import sys
import urllib.parse
import uuid

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/florist_questions")
results = []


def check(name, ok, info=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" — {info}"))


def norm(t):
    return t.replace("\u00a0", " ").replace("\u202f", " ")


def watch(page, bag):
    page.on("console", lambda m: bag.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bag.append(f"pageerror: {e}"))
    page.add_init_script("document.addEventListener('securitypolicyviolation', e => console.error('CSP ' + e.violatedDirective))")


def demo(page, role):
    page.goto(BASE + "/#login")
    page.evaluate("localStorage.clear()")
    page.goto(BASE + f"/?r={role}{uuid.uuid4().hex[:4]}#login")
    page.wait_for_selector(f"#d-{role}")
    page.click(f"#d-{role}")
    page.wait_for_selector(".shell")


def wait_text(page, sel, text, ms=12000):
    for _ in range(ms // 250):
        if page.query_selector(sel) and text in norm(page.inner_text(sel)):
            return True
        page.wait_for_timeout(250)
    return False


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    fc = br.new_context(**phone); fl = fc.new_page(); fbag = []; watch(fl, fbag)
    mc = br.new_context(viewport={"width": 1366, "height": 900}); mg = mc.new_page(); mbag = []; watch(mg, mbag)
    demo(fl, "florist"); demo(mg, "manager")

    # флорист: очередь
    fl.wait_for_selector("a.fcard")
    q = norm(fl.inner_text("#fcols"))
    # метка показывается, когда до срока ≤ 2 ч или заказ опаздывает; ночью до дневных заказов дальше — метки быть не должно
    import re as _re
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    now = _dt.now(_tz(_td(hours=5)))
    soon = [t for t in _re.findall(r"^(\d\d):(\d\d)$", fl.inner_text("#fcols"), _re.M) if int(t[0]) * 60 + int(t[1]) - (now.hour * 60 + now.minute) <= 120]
    has = "Через" in q or "Опаздывает" in q
    check("очередь флориста: метка срока ровно у заказов в ближайшие 2 ч", has == bool(soon), (soon, q[:200]))
    fl.screenshot(path=f"{OUT}/florist_queue.png")
    fl.locator("a.fcard", has_text="Букет «Нежность»").click(); fl.wait_for_selector(".big-time")
    done = fl.locator("#done").bounding_box()
    check("«Букет собран» видна без прокрутки (над нижним меню)", done and done["y"] + done["height"] <= 844 - 56, str(done))
    check("подсказка «Отмечено 0 из 4»", "Отмечено 0 из 4" in fl.inner_text("#view"))
    fl.screenshot(path=f"{OUT}/florist_work.png")
    fl.click("#ask"); fl.wait_for_selector("#qtext")
    fl.click('[data-pre="Нет нужных цветов — чем заменить?"]')
    check("готовый вопрос подставляется", fl.input_value("#qtext") == "Нет нужных цветов — чем заменить?")
    fl.fill("#qtext", "Нет кремовых роз — можно белые?")
    fl.screenshot(path=f"{OUT}/florist_ask.png")
    fl.click(".modal .btn.pri")
    check("вопрос виден флористу в заказе", wait_text(fl, ".qa-card", "Нет кремовых роз"))

    # менеджер: доска и ответ
    mg.goto(BASE + "/#board"); mg.wait_for_selector("a.oc")
    check("на доске — «Вопрос флориста»", wait_text(mg, "#list", "Вопрос флориста"))
    check("счётчик вопросов в меню «Заказы»", mg.inner_text('.side [data-count="board"]').strip() == "1")
    mg.locator("a.oc", has_text="Вопрос флориста").click(); mg.wait_for_selector("#qbox")
    check("в заказе — вопрос и поле ответа", "Нет кремовых роз" in mg.inner_text("#qbox"))
    mg.click('[data-quick="Да, можно"]')
    mg.wait_for_timeout(9000)  # опрос не должен стереть начатый ответ
    check("начатый ответ не стирается обновлением экрана", mg.query_selector("#ans") and mg.input_value("#ans") == "Да, можно")
    mg.screenshot(path=f"{OUT}/manager_question.png", full_page=True)
    mg.click('[data-act="answer"]')
    check("после ответа блок вопроса исчезает", wait_text(mg, ".tl", "Ответ менеджера") and not mg.query_selector("#qbox"))
    check("в истории: вопрос и ответ", "Вопрос флориста" in mg.inner_text(".tl"))

    # флорист получает ответ
    check("флорист видит ответ менеджера", wait_text(fl, ".qa-card", "Да, можно", 15000))
    fl.screenshot(path=f"{OUT}/florist_answer.png")

    # WhatsApp на карточке заказа
    mg.goto(BASE + "/#board"); mg.wait_for_selector("a.oc")
    mg.click('[data-d="tomorrow"]'); mg.wait_for_timeout(600)
    mg.locator("a.oc", has_text="Нурлан").click(); mg.wait_for_selector("#contact")
    links = {a.inner_text(): a.get_attribute("href") for a in mg.query_selector_all("#contact a.btn")}
    check("WhatsApp заказчику: «Заказ принят», «Курьер выехал», «Напомнить об оплате»",
          {"Заказ принят", "Курьер выехал", "Напомнить об оплате"} <= set(links), str(list(links)))
    rem = urllib.parse.unquote(links.get("Напомнить об оплате", "")).replace("\u00a0", " ")
    check("напоминание: номер заказчика и остаток 26 000 ₸", rem.startswith("https://wa.me/77000000008?text=") and "26 000 ₸" in rem, rem)
    pre = urllib.parse.unquote(links.get("Предупредить о доставке", ""))
    check("получателю — его номер, а не заказчика", pre.startswith("https://wa.me/77000000012?"), pre)
    check("ссылки открываются в новой вкладке", all(a.get_attribute("target") == "_blank" for a in mg.query_selector_all("#contact a.btn")))
    mg.screenshot(path=f"{OUT}/manager_whatsapp.png", full_page=True)
    check("консоль и CSP чистые (флорист)", not fbag, str(fbag[:3]))
    check("консоль и CSP чистые (менеджер)", not mbag, str(mbag[:3]))
    br.close()
print(f"\nИТОГО: {sum(results)} из {len(results)}")
sys.exit(0 if all(results) else 1)
