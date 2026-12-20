#!/usr/bin/env python3
"""Проверка живого адреса: python3 scripts/smoke.py https://ваш-адрес
Только стандартная библиотека. Проверяет здоровье, вход, все основные запросы, ссылки и скорость."""
import json, re, sys, time, urllib.request, urllib.error

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ok = fail = 0


def call(method, path, body=None, token=None, timeout=15):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read(); st = r.status
    except urllib.error.HTTPError as e:
        raw = e.read(); st = e.code
    ms = (time.time() - t) * 1000
    try:
        data = json.loads(raw)
    except Exception:
        data = raw
    return st, data, ms


def check(name, cond, info=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + name + (f" [{info}]" if info and not cond else ""))


st, d, ms = call("GET", "/api/health", timeout=60)  # первый запрос может будить «спящий» хостинг
check("health", st == 200, st)
print(f"  первый ответ: {ms:.0f} мс")
st, html, ms = call("GET", "/")
check("главная страница отдаётся", st == 200 and b"<div" in html if isinstance(html, bytes) else st == 200)
for asset in re.findall(rb'(?:src|href)="(/[^"]+\.(?:js|css))"', html if isinstance(html, bytes) else b""):
    s, _, m = call("GET", asset.decode())
    check(f"файл {asset.decode()}", s == 200 and m < 3000, f"{s} {m:.0f}мс")
st, d, _ = call("POST", "/api/auth/demo", {"role": "manager"})
check("демо-вход менеджера", st == 200 and "token" in d, st)
tok = d["token"]
slow = []
for p in ["/api/me", "/api/config", "/api/orders?date=all", "/api/clients", "/api/stock", "/api/team"]:
    s, _, m = call("GET", p, token=tok)
    check(f"GET {p}", s == 200, s)
    if m > 1500: slow.append((p, round(m)))
check("все запросы быстрее 1.5 с", not slow, slow)
s, me, _ = call("GET", "/api/me", token=tok)
check("флаги функций в /api/me", s == 200 and {"parse_v2", "form_draft", "onboarding"} <= set(me.get("tenant", {}).get("features", {})), s)
s, _, _ = call("POST", "/api/track", {"name": "nope", "props": {}}, token=tok)
check("неизвестное событие отклоняется (422)", s == 422, s)
s, _, _ = call("GET", "/api/orders")
check("без токена доступ закрыт (401)", s == 401, s)
s, _, _ = call("GET", "/#нет-такой-страницы")
check("прямые ссылки отдают приложение", s == 200, s)
s, d, _ = call("POST", "/api/auth/demo", {"role": "florist"})
check("демо-вход флориста", s == 200)
s, d2, _ = call("GET", "/api/orders?date=all", token=d["token"])
check("флорист не видит телефон и цену", s == 200 and all("phone" not in o and "price" not in o for o in d2["orders"]))
s, d, _ = call("POST", "/api/auth/demo", {"role": "director"}, timeout=60)
check("демо-вход директора", s == 200 and d.get("user", {}).get("role") == "director", s)
if s == 200:
    for p in ["/api/fin/meta", "/api/fin/overview", "/api/fin/entries", "/api/fin/payroll", "/api/fin/recurring", "/api/fin/taxes", "/api/fin/report"]:
        s2, _, m = call("GET", p, token=d["token"])
        check(f"GET {p}", s2 == 200 and m < 3000, f"{s2} {m:.0f}мс")
s, _, _ = call("GET", "/api/fin/overview", token=tok)
check("менеджеру финансы закрыты (403)", s == 403, s)
print(f"\nИТОГО: {ok} из {ok + fail}")
sys.exit(1 if fail else 0)
