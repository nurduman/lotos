"""Карточка заказа: полоса главного (когда, куда, букет, оплата) и разделы. Компьютер и iPhone.
Запуск: bash scripts/devserver.sh && python3 e2e/order_card.py"""
import os
import sys
import uuid
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"; OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/order_card")
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
res = []
def check(n, ok, info=""):
    res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))
def demo(pg, role):
    pg.goto(BASE + "/#login"); pg.evaluate("localStorage.clear()"); pg.goto(BASE + f"/?r={uuid.uuid4().hex[:4]}#login")
    pg.click(f"#d-{role}"); pg.wait_for_selector(".shell")
os.makedirs(OUT, exist_ok=True)
errs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    mg = b.new_page(viewport={"width": 1366, "height": 900}); mg.on("pageerror", lambda e: errs.append(str(e)))
    mg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    demo(mg, "manager")
    tok = mg.evaluate("localStorage.getItem('crm_token')")
    o = mg.evaluate("""async () => { const r = await fetch('/api/orders', {method: 'POST', headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('crm_token')},
      body: JSON.stringify({name: 'Карточка Проверка', phone: '+7 701 333 22 11', recipient_name: 'Мама', recipient_phone: '', items: 'Пионы 15 шт', card: 'С днём рождения!',
      due_date: (await fetch('/api/config').then(r => r.json())).today, due_time: '23:59', channel: 'WhatsApp', price: 30000, paid: 10000, pay_method: 'Kaspi',
      addr_parts: {city: 'Алматы', street: 'Абая проспект', house: '10/1', entrance: '2', floor: '5', apt: '12', intercom: '12К', kind: 'flat'}})}); return r.json(); }""")["order"]
    mg.goto(BASE + f"/#order/{o['id']}"); mg.wait_for_selector("#ofocus")
    tiles = [t.replace("\u00a0", " ") for t in mg.locator(".ftile").all_inner_texts()]
    check("полоса главного: когда, куда, букет, оплата", len(tiles) == 4 and "Абая проспект, 10/1" in tiles[1] and "кв. 12" in tiles[1] and "Пионы" in tiles[2] and "Осталось 20 000" in tiles[3], tiles)
    check("долг подсвечен", "is-due" in mg.get_attribute(".ftile[data-jump=payment]", "class"))
    for sid, title in (("s-client", "Заказчик"), ("s-recipient", "Получатель"), ("s-delivery", "Доставка"), ("s-bouquet", "Букет"), ("payment", "Оплата")):
        check(f"раздел «{title}» — отдельная карточка", title in mg.inner_text(f"#{sid} h2"))
    facts = mg.locator(".addr-facts span").all_inner_texts()
    check("адрес: подъезд, этаж, квартира, домофон отдельно", [f.split("\n")[0] for f in facts] == ["Подъезд", "Этаж", "Квартира", "Домофон"], facts)
    check("получатель без телефона — предупреждение", "Нет телефона" in mg.inner_text("#s-recipient"))
    mg.screenshot(path=f"{OUT}/order_desktop.png", full_page=True)
    mg.click(".ftile[data-jump=s-bouquet]"); mg.wait_for_timeout(600)
    check("плитка ведёт к разделу", mg.evaluate("scrollY") > 200)
    mg.click('[data-act="edit"]'); mg.wait_for_selector("#ap-street")
    check("правка: форма вместо разделов, полоса скрыта", not mg.is_visible("#ofocus") and mg.input_value("#ap-apt") == "12")
    mg.click("#cancel"); mg.wait_for_selector("#ofocus")
    check("отмена правки возвращает разделы", mg.is_visible("#s-client"))
    ph = b.new_page(**p.devices["iPhone 13"]); ph.on("pageerror", lambda e: errs.append(str(e)))
    demo(ph, "manager"); ph.goto(BASE + f"/#order/{o['id']}"); ph.wait_for_selector("#ofocus")
    ov = ph.evaluate("document.documentElement.scrollWidth - innerWidth")
    check("телефон: без горизонтальной прокрутки", ov <= 0, ov)
    hs = [t.bounding_box()["height"] for t in ph.locator(".ftile").all()]
    check("телефон: плитки не меньше 44 px", min(hs) >= 44, hs)
    ph.screenshot(path=f"{OUT}/order_mobile.png", full_page=True)
    check("нет ошибок в консоли", not errs, errs[:3])
    b.close()
print(f"\nИТОГО: {sum(res)} из {len(res)} проверок")
sys.exit(0 if all(res) else 1)
