"""Хранимый XSS: полезная нагрузка во всех текстовых полях, обход экранов трёх ролей (локальный стенд)."""
import json, random, datetime, sys
from playwright.sync_api import sync_playwright
import urllib.request

BASE = "http://127.0.0.1:8765"
P = '<img src=x onerror="window.__xss=(window.__xss||0)+1">'
P2 = '"><svg onload="window.__xss=(window.__xss||0)+1">'
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + "/api" + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


sfx = random.randint(1000, 9999)
st, r = call("POST", "/auth/register", {"studio": "XSS " + P, "name": "Dir " + P2, "email": f"xss{sfx}@example.test", "password": "Passw0rd!x"})
d = r["token"]
creds = {}
for role in ("manager", "florist"):
    e = f"x{role}{sfx}@example.test"
    call("POST", "/team", {"name": role + P, "email": e, "password": "Passw0rd!x", "role": role}, d)
    creds[role] = e
m = call("POST", "/auth/login", {"email": creds["manager"], "password": "Passw0rd!x"})[1]["token"]
tom = (datetime.date.today()).isoformat()
o = call("POST", "/orders", {"name": "Имя " + P, "phone": "+77011112233", "addr": "Адрес " + P2, "due_date": tom, "due_time": "18:00",
                             "items": "Состав " + P, "pack": "Упак " + P, "card": "Открытка " + P2, "comment": "Комм " + P, "price": 1000, "send": True}, m)[1]["order"]
call("PATCH", f"/orders/{o['id']}", {"comment": "Правка " + P2, "notify": True}, m)
call("PATCH", f"/clients/{o['client_id']}", {"note": "Заметка " + P}, m)
call("POST", "/stock", {"name": "Цветок " + P, "unit": "ш" + P2[:8], "qty": 3, "min_qty": 5}, m)
call("POST", "/fin/entries", {"kind": "expense", "category": "Аренда", "amount": 10, "account": "Наличные", "note": "Опер " + P}, d)
call("POST", "/fin/recurring", {"name": "Пост " + P, "category": "Аренда", "amount": 10, "pay_day": 3}, d)
call("POST", "/fin/staff", {"name": "Сотр " + P, "position": "Долж " + P2, "salary": 1000}, d)
o2 = call("POST", "/orders", {"name": "Отмена " + P, "phone": "+77011112234", "addr": "ул. 2", "due_date": tom, "due_time": "19:30", "items": "x", "price": 5}, m)[1]["order"]
call("POST", f"/orders/{o2['id']}/status", {"status": "cancelled", "reason": "Причина " + P}, m)

hits = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    for role, email in (("director", f"xss{sfx}@example.test"), ("manager", creds["manager"]), ("florist", creds["florist"])):
        ctx = b.new_context(viewport={"width": 1366, "height": 860})
        page = ctx.new_page()
        page.on("dialog", lambda dlg: dlg.dismiss())
        page.goto(BASE + "/#login"); page.wait_for_selector("#l-email")
        page.fill("#l-email", email); page.fill("#l-pw", "Passw0rd!x"); page.click("button[type=submit]")
        page.wait_for_function("!!localStorage.getItem('crm_token')"); page.wait_for_timeout(800)
        routes = {"director": ["fin", "money", "payroll", "fixed", "taxes", "reports", "board", "log", "team", "clients", f"client/{o['client_id']}", f"order/{o['id']}", f"order/{o2['id']}", "stock", "more"],
                  "manager": ["board", f"order/{o['id']}", "clients", f"client/{o['client_id']}", "stock", "log", "team", "more"],
                  "florist": ["assembly", f"work/{o['id']}", "stock", "more"]}[role]
        for rt in routes:
            page.goto(BASE + "/#" + rt); page.wait_for_timeout(700)
            # открыть историю склада, если есть
            v = page.evaluate("window.__xss || 0")
            visible_payload = page.evaluate("document.body.innerText.includes('onerror=')")
            hits[f"{role}:{rt.split('/')[0]}"] = (v, visible_payload)
        ctx.close()
    b.close()
print(json.dumps(hits, ensure_ascii=False))
print("TOTAL_EXECUTIONS", sum(v[0] for v in hits.values()))
