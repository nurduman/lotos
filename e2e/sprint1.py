"""Браузерная проверка спринта 1 на локальном стенде (http://127.0.0.1:8765)."""
import os
import json
import sys
import uuid

import requests
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")
OUT = os.environ.get("E2E_OUT", "/tmp/e2e-shots/sprint1")
results, problems = [], []


def check(name, ok, info=""):
    results.append((name, bool(ok), info))
    if not ok:
        problems.append(f"{name}: {info}")


def watch(page, bag):
    page.on("console", lambda m: bag.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: bag.append(f"pageerror: {e}"))


def demo(page, role):
    page.goto(BASE + "/#login")
    page.evaluate("localStorage.clear()")
    page.goto(BASE + f"/?r={role}{uuid.uuid4().hex[:4]}#login")
    page.wait_for_selector(f"#d-{role}")
    page.click(f"#d-{role}")
    page.wait_for_selector(".shell")


os.makedirs(OUT, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])

    # ---------- CSP: обход экранов без нарушений ----------
    for role, routes in [("manager", ["board", "new", "clients", "stock", "log", "team"]),
                         ("director", ["fin", "money", "fixed", "payroll", "taxes", "reports", "team"]),
                         ("florist", ["assembly"])]:
        ctx = br.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        bag = []
        watch(page, bag)
        page.add_init_script("document.addEventListener('securitypolicyviolation', e => console.error('CSP ' + e.violatedDirective + ' ' + e.blockedURI))")
        demo(page, role)
        for r in routes:
            page.goto(BASE + "/#" + r)
            page.wait_for_timeout(700)
        if role == "manager":
            page.goto(BASE + "/#board")
            page.wait_for_selector("a.oc")
            page.click("a.oc")
            page.wait_for_selector("#details")
            page.wait_for_timeout(500)
        if role == "director":
            page.goto(BASE + "/#team")
            page.wait_for_timeout(600)
            txt = page.inner_text("#view")
            check("демо: команда без почт и без формы добавления", "@" not in txt and "Зарегистрируйте свою студию" in txt and page.query_selector("#tf") is None
                  and page.query_selector("[data-tog]") is None, txt[:200])
            page.screenshot(path=f"{OUT}/demo_team.png")
            page.goto(BASE + "/#taxes")
            page.wait_for_selector("#sf")
            check("демо: ставки налогов только для просмотра", page.eval_on_selector("#sf fieldset", "f => f.disabled"))
        csp = [x for x in bag if "CSP" in x or "Content Security Policy" in x]
        check(f"CSP без нарушений ({role})", not csp, csp[:3])
        check(f"консоль без ошибок ({role})", not bag, bag[:5])
        ctx.close()

    # ---------- RM-20: телефон, касания и шрифт полей ----------
    ctx = br.new_context(**p.devices["iPhone 13"])
    page = ctx.new_page()
    demo(page, "manager")
    small, fonts = {}, {}
    for r in ["board", "new", "clients", "stock", "more"]:
        page.goto(BASE + "/#" + r)
        page.wait_for_timeout(800)
        res = page.evaluate("""() => {
          const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden'; };
          const tiny = [...document.querySelectorAll('button, .btn, .chip, .tabbar a, input, select, textarea')].filter(vis)
            .filter(e => !(e.type === 'checkbox' || e.type === 'radio')).map(e => [e.tagName + '.' + e.className + ' ' + (e.textContent || e.id).trim().slice(0, 20), Math.round(e.getBoundingClientRect().height)])
            .filter(([, h]) => h < 44);
          const f = [...document.querySelectorAll('input, select, textarea')].filter(vis).filter(e => !['checkbox', 'radio'].includes(e.type)).map(e => parseFloat(getComputedStyle(e).fontSize)).filter(x => x < 16);
          return {tiny, f};
        }""")
        if res["tiny"]:
            small[r] = res["tiny"][:6]
        if res["f"]:
            fonts[r] = res["f"][:6]
    page.goto(BASE + "/#new")
    page.wait_for_timeout(600)
    page.screenshot(path=f"{OUT}/phone_new.png")
    check("телефон: все цели касания ≥ 44 px", not small, json.dumps(small, ensure_ascii=False))
    check("телефон: шрифт полей ≥ 16 px", not fonts, json.dumps(fonts))
    ctx.close()

    # ---------- RM-01: конфликт правок в интерфейсе ----------
    ctx = br.new_context(viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    bag = []
    watch(page, bag)
    demo(page, "manager")
    token = page.evaluate("localStorage.getItem('crm_token')")
    H = {"Authorization": f"Bearer {token}"}
    cfg = requests.get(BASE + "/api/config").json()
    from datetime import date, timedelta
    d = (date.fromisoformat(cfg["today"]) + timedelta(days=12)).isoformat()
    u = uuid.uuid4().hex[:6]
    o = requests.post(BASE + "/api/orders", headers=H, json={"name": f"Конфликт {u}", "phone": f"+7701{int(u, 16) % 10_000_000:07d}", "addr": f"ул. Конфликтная {u}",
                                                             "due_date": d, "due_time": "13:00", "items": "Розы 7 шт.", "price": 25000}).json()["order"]
    page.goto(BASE + f"/#order/{o['id']}")
    page.wait_for_selector("[data-act=edit]")
    page.click("[data-act=edit]")
    page.wait_for_selector("#f-price")
    # пока экран открыт, коллега меняет сумму и комментарий
    r = requests.patch(BASE + f"/api/orders/{o['id']}", headers=H, json={"price": 30000, "comment": "Коллега: позвонить", "base_rev": o["rev"]})
    check("коллега сохраняет правку", r.status_code == 200, r.text[:200])
    page.fill("#f-price", "10000")
    page.click("#save")
    page.wait_for_selector("#stale .alert")
    banner = page.inner_text("#stale")
    check("баннер конфликта показывает чужую правку", "Сумма" in banner and "30 000" in banner.replace("\u00a0", " ").replace("\u202f", " "), banner)
    check("своё значение суммы сохранено в поле", page.input_value("#f-price") == "10000")
    check("нетронутое поле подтянуло свежее значение", page.input_value("#f-comment") == "Коллега: позвонить", page.input_value("#f-comment"))
    check("поле суммы подсвечено", page.query_selector("[data-fld=price].err") is not None)
    page.screenshot(path=f"{OUT}/stale_banner.png")
    page.click("#save")
    page.wait_for_selector("#details dl")
    fin = requests.get(BASE + f"/api/orders/{o['id']}", headers=H).json()["order"]
    check("повторное сохранение применило мою сумму и сохранило комментарий коллеги", fin["price"] == 10000 and fin["comment"] == "Коллега: позвонить", fin)
    # правка без изменений не отправляет запрос
    page.click("[data-act=edit]")
    page.wait_for_selector("#save")
    page.click("#save")
    page.wait_for_selector("#details dl")
    check("сохранение без изменений не меняет ревизию", requests.get(BASE + f"/api/orders/{o['id']}", headers=H).json()["order"]["rev"] == fin["rev"])
    check("консоль без ошибок (конфликт)", not [x for x in bag if "409" not in x], bag[:5])
    ctx.close()
    br.close()

for n, ok, info in results:
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" — {info}"))
print(f"\nИТОГО: {sum(ok for _, ok, _ in results)} из {len(results)}")
sys.exit(1 if problems else 0)
