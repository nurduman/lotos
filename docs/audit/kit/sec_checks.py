"""Проверки безопасности ТОЛЬКО на локальном стенде 127.0.0.1:8765 (база crm_test).
Две студии A и B, роли, матрица прав, межстуденческий доступ, JWT, перебор, утечки."""
import json, urllib.request, urllib.parse, random, time, base64, hmac, hashlib, uuid, datetime

BASE = "http://127.0.0.1:8765/api"
LOCAL_TEST_SECRET = "test-secret-test-secret-test-secret"  # секрет тестового сервера из backend/tests/server.py


def call(method, path, body=None, token=None, raw=None, headers=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}
    req = urllib.request.Request(BASE + path, method=method, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b or b"{}"), dict(e.headers)
        except Exception:
            return e.code, {"raw": b[:200].decode(errors="replace")}, dict(e.headers)


out = {}
sfx = random.randint(10000, 99999)
tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()


def studio(name):
    st, r, _ = call("POST", "/auth/register", {"studio": name, "name": "Директор " + name, "email": f"dir{name.lower()}{sfx}@example.test", "password": "Passw0rd!x"})
    assert st == 201, (st, r)
    d = r["token"]
    team = {}
    for role in ("manager", "florist"):
        email = f"{role}{name.lower()}{sfx}@example.test"
        s2, r2, _ = call("POST", "/team", {"name": role + name, "email": email, "password": "Passw0rd!x", "role": role}, d)
        assert s2 in (200, 201), (s2, r2)
        team[role] = call("POST", "/auth/login", {"email": email, "password": "Passw0rd!x"})[1]["token"]
    team["director"] = d
    m = team["manager"]
    o_sent = call("POST", "/orders", {"name": "Клиент " + name, "phone": f"+7705{random.randint(1000000, 9999999)}", "addr": "ул. " + name, "due_date": tomorrow,
                                      "due_time": "12:00", "items": "Розы", "price": 15000, "send": True}, m)[1]["order"]
    o_new = call("POST", "/orders", {"name": "Тайный " + name, "phone": f"+7706{random.randint(1000000, 9999999)}", "addr": "пр. " + name, "due_date": tomorrow,
                                     "due_time": "17:00", "items": "Пионы", "price": 30000}, m)[1]["order"]
    stock = call("POST", "/stock", {"name": "Роза " + name, "unit": "шт", "qty": 50, "min_qty": 5}, m)[1]
    stock = stock.get("item", stock)
    entry = call("POST", "/fin/entries", {"kind": "expense", "category": "Аренда", "amount": 100000, "account": "Наличные", "note": "аренда " + name}, d)[1]["entry"]
    rec = call("POST", "/fin/recurring", {"name": "Аренда " + name, "category": "Аренда", "amount": 200000, "pay_day": 5}, d)[1]["item"]
    staff = call("POST", "/fin/staff", {"name": "Сотрудник " + name, "salary": 150000}, d)[1]["staff"]
    call("POST", "/fin/payroll/accrue", {"items": [{"staff_id": staff["id"]}]}, d)
    pay = [x for x in call("GET", "/fin/payroll", None, d)[1]["rows"] if x.get("saved")][0]
    users = call("GET", "/team", None, d)[1]["users"]
    return {"tok": team, "order_sent": o_sent, "order_new": o_new, "client": o_new["client_id"], "stock": stock, "entry": entry, "rec": rec,
            "staff": staff, "payroll": pay, "users": users}


A, B = studio("Альфа"), studio("Бета")
out["setup"] = "ok"

# ---------- 1. Межстуденческий доступ: студия B по идентификаторам студии A ----------
bd, bm, bf = B["tok"]["director"], B["tok"]["manager"], B["tok"]["florist"]
cross = [
    ("GET", f"/orders/{A['order_new']['id']}", None, bm), ("GET", f"/orders/{A['order_sent']['id']}", None, bf),
    ("PATCH", f"/orders/{A['order_new']['id']}", {"comment": "взлом"}, bm), ("POST", f"/orders/{A['order_new']['id']}/send", {}, bm),
    ("POST", f"/orders/{A['order_new']['id']}/status", {"status": "cancelled"}, bm),
    ("POST", f"/orders/{A['order_sent']['id']}/ack", {"rev": 1}, bf),
    ("GET", f"/clients/{A['client']}", None, bm), ("PATCH", f"/clients/{A['client']}", {"note": "взлом"}, bm),
    ("POST", f"/stock/{A['stock']['id']}/writeoff", {"qty": 1, "reason": "взлом"}, bf),
    ("POST", f"/stock/{A['stock']['id']}/receive", {"qty": 1}, bm),
    ("POST", f"/team/{[u for u in A['users'] if u['role'] == 'manager'][0]['id']}/active", {"active": False}, bd),
    ("DELETE", f"/fin/entries/{A['entry']['id']}", None, bd), ("PATCH", f"/fin/recurring/{A['rec']['id']}", {"amount": 1}, bd),
    ("POST", f"/fin/recurring/{A['rec']['id']}/post", {}, bd), ("PATCH", f"/fin/staff/{A['staff']['id']}", {"salary": 1}, bd),
    ("POST", f"/fin/payroll/{A['payroll']['id']}/pay", {}, bd), ("DELETE", f"/fin/payroll/{A['payroll']['id']}", None, bd),
    ("POST", "/fin/payroll/accrue", {"items": [{"staff_id": A["staff"]["id"]}]}, bd),
    ("POST", "/fin/staff", {"name": "x", "salary": 1, "user_id": [u for u in A['users'] if u['role'] == 'manager'][0]['id']}, bd),
]
out["cross_tenant"] = [(m, p.split("/")[1] + "/" + p.split("/")[2] if p.count("/") > 1 else p, call(m, p, b, t)[0]) for m, p, b, t in cross]
# списки B не содержат данных A
names_b = json.dumps(call("GET", "/orders?date=all", None, bm)[1], ensure_ascii=False) + json.dumps(call("GET", "/clients", None, bm)[1], ensure_ascii=False) \
    + json.dumps(call("GET", "/stock", None, bm)[1], ensure_ascii=False) + json.dumps(call("GET", "/fin/entries", None, bd)[1], ensure_ascii=False) \
    + json.dumps(call("GET", "/events", None, bm)[1], ensure_ascii=False) + json.dumps(call("GET", "/team", None, bd)[1], ensure_ascii=False) \
    + json.dumps(call("GET", "/fin/export?from=2026-01-01&to=2026-12-31", None, bd)[1], ensure_ascii=False)
out["B_lists_contain_A"] = "Альфа" in names_b
# данные A не изменились
ad = A["tok"]["director"]
ao = call("GET", f"/orders/{A['order_new']['id']}", None, A["tok"]["manager"])[1]["order"]
out["A_order_intact"] = ao["status"] == "new" and ao["comment"] == "" and ao["sent_rev"] == 0
out["A_entry_intact"] = any(e["id"] == A["entry"]["id"] for e in call("GET", "/fin/entries", None, ad)[1]["entries"])
out["A_stock_intact"] = [x for x in call("GET", "/stock", None, A["tok"]["manager"])[1]["items"] if x["id"] == A["stock"]["id"]][0]["qty"] == 50

# ---------- 2. Матрица прав ----------
fake = str(uuid.uuid4())
routes = [("GET", "/me"), ("GET", "/orders"), ("POST", "/orders/parse"), ("POST", "/orders/check-duplicates"), ("POST", "/orders"),
          ("GET", f"/orders/{A['order_new']['id']}"), ("PATCH", f"/orders/{fake}"), ("POST", f"/orders/{fake}/send"), ("POST", f"/orders/{fake}/ack"),
          ("POST", f"/orders/{fake}/complete"), ("POST", f"/orders/{fake}/status"), ("GET", "/events"), ("GET", "/clients"), ("GET", f"/clients/{fake}"),
          ("PATCH", f"/clients/{fake}"), ("GET", "/stock"), ("POST", "/stock"), ("POST", f"/stock/{fake}/receive"), ("POST", f"/stock/{fake}/writeoff"),
          ("GET", "/stock/moves"), ("GET", "/team"), ("POST", "/team"), ("POST", f"/team/{fake}/active"), ("POST", "/track"),
          ("GET", "/fin/meta"), ("GET", "/fin/overview"), ("GET", "/fin/entries"), ("POST", "/fin/entries"), ("DELETE", f"/fin/entries/{fake}"),
          ("GET", "/fin/recurring"), ("POST", "/fin/recurring"), ("PATCH", f"/fin/recurring/{fake}"), ("POST", f"/fin/recurring/{fake}/post"),
          ("POST", "/fin/recurring/post-all"), ("GET", "/fin/staff"), ("POST", "/fin/staff"), ("PATCH", f"/fin/staff/{fake}"), ("GET", "/fin/payroll"),
          ("POST", "/fin/payroll/accrue"), ("POST", f"/fin/payroll/{fake}/pay"), ("DELETE", f"/fin/payroll/{fake}"), ("GET", "/fin/taxes"),
          ("POST", "/fin/taxes/pay"), ("PATCH", "/fin/settings"), ("GET", "/fin/report"), ("GET", "/fin/export?from=2026-01-01&to=2026-12-31")]
matrix = []
for m, p in routes:
    body = None if m in ("GET", "DELETE") else {}
    if p == "/fin/recurring/post-all":
        body = {"month": "1990-01"}  # пустой месяц, ничего не проводится
    row = {"route": f"{m} /api{p.replace(fake, '{id}').replace(A['order_new']['id'], '{id}')}"}
    row["anon"] = call(m, p, body)[0]
    for role in ("florist", "manager", "director"):
        row[role] = call(m, p, body, A["tok"][role])[0]
    matrix.append(row)
out["matrix"] = matrix

# ---------- 3. Флорист и чужие для него заказы, урезанные поля ----------
af = A["tok"]["florist"]
out["florist_unsent_order"] = call("GET", f"/orders/{A['order_new']['id']}", None, af)[0]
fv = call("GET", f"/orders/{A['order_sent']['id']}", None, af)[1]["order"]
out["florist_view_keys_leak"] = sorted(k for k in ("phone", "addr", "price", "pay", "channel", "client_id", "name") if k in fv)
fl = call("GET", "/orders?date=all", None, af)[1]["orders"]
out["florist_list_ids"] = [o["number"] for o in fl]
out["florist_list_has_price"] = any("price" in o or "phone" in o for o in fl)
out["florist_stock_moves"] = call("GET", "/stock/moves", None, af)[0]

# ---------- 4. Повышение прав в команде ----------
am = A["tok"]["manager"]
out["manager_adds_director"] = call("POST", "/team", {"name": "x", "email": f"x{sfx}@example.test", "password": "Passw0rd!x", "role": "director"}, am)[:2]
dir_id = [u for u in A["users"] if u["role"] == "director"][0]["id"]
out["manager_disables_director"] = call("POST", f"/team/{dir_id}/active", {"active": False}, am)[0]
out["manager_disables_self"] = None
# отключённый сотрудник теряет доступ сразу
fl_id = [u for u in call("GET", "/team", None, ad)[1]["users"] if u["role"] == "florist"][0]["id"]
call("POST", f"/team/{fl_id}/active", {"active": False}, ad)
out["disabled_user_token"] = call("GET", "/me", None, af)[0]
call("POST", f"/team/{fl_id}/active", {"active": True}, ad)
# массовое присвоение: лишние поля в PATCH заказа
call("PATCH", f"/orders/{A['order_new']['id']}", {"status": "done", "tenant_id": B["users"][0]["id"], "number": 1, "rev": 999, "sent_rev": 5}, am)
ao2 = call("GET", f"/orders/{A['order_new']['id']}", None, am)[1]["order"]
out["mass_assignment_ignored"] = ao2["status"] == "new" and ao2["number"] != 1 and ao2["sent_rev"] == 0

# ---------- 5. JWT ----------
def b64(x): return base64.urlsafe_b64encode(x).rstrip(b"=").decode()
claims = json.loads(base64.urlsafe_b64decode(am.split(".")[1] + "=="))
out["jwt_claims_keys"] = sorted(claims)
out["jwt_ttl_hours"] = (claims["exp"] - claims["iat"]) / 3600
none_tok = b64(json.dumps({"alg": "none", "typ": "JWT"}).encode()) + "." + b64(json.dumps(claims).encode()) + "."
out["jwt_alg_none"] = call("GET", "/me", None, none_tok)[0]
wrong = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()) + "." + b64(json.dumps(claims).encode())
wrong += "." + b64(hmac.new(b"wrong-secret-wrong-secret-123", wrong.encode(), hashlib.sha256).digest())
out["jwt_wrong_secret"] = call("GET", "/me", None, wrong)[0]
# подмена студии в токене (подписан тестовым секретом стенда): пользователь A + студия B
def sign(cl):
    h = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()) + "." + b64(json.dumps(cl).encode())
    return h + "." + b64(hmac.new(LOCAL_TEST_SECRET.encode(), h.encode(), hashlib.sha256).digest())
b_tid = json.loads(base64.urlsafe_b64decode(bm.split(".")[1] + "=="))["tid"]
out["jwt_userA_tenantB"] = call("GET", "/orders?date=all", None, sign({**claims, "tid": b_tid}))[:2][0]
out["jwt_expired"] = call("GET", "/me", None, sign({**claims, "iat": 1, "exp": 2}))[0]
# выход из системы: токен действует до истечения срока
out["logout_endpoint_exists"] = call("POST", "/auth/logout", {}, am)[0]

# ---------- 6. Перебор и раскрытие учётных записей ----------
r1 = call("POST", "/auth/login", {"email": f"managerальфа{sfx}@example.test", "password": "wrong"})
r2 = call("POST", "/auth/login", {"email": f"nobody{sfx}@example.test", "password": "wrong"})
out["login_wrong_pw_vs_unknown_email"] = [(r1[0], r1[1]["error"]["message"]), (r2[0], r2[1]["error"]["message"])]
t0 = time.time(); call("POST", "/auth/login", {"email": f"managerальфа{sfx}@example.test", "password": "wrong2"}); t_known = time.time() - t0
t0 = time.time(); call("POST", "/auth/login", {"email": f"nobody2{sfx}@example.test", "password": "wrong"}); t_unknown = time.time() - t0
out["login_timing_ms_known_vs_unknown"] = [round(t_known * 1000), round(t_unknown * 1000)]
out["register_existing_email"] = call("POST", "/auth/register", {"studio": "x", "name": "x", "email": f"managerальфа{sfx}@example.test", "password": "Passw0rd!x"})[:2]
codes = [call("POST", "/auth/login", {"email": f"brute{sfx}@example.test", "password": f"p{i}"})[0] for i in range(12)]
out["brute_12_same_email"] = codes
codes2 = [call("POST", "/auth/login", {"email": f"spray{i}{sfx}@example.test", "password": "p"})[0] for i in range(15)]
out["spray_15_emails_one_ip"] = codes2
out["xff_spoof_bypass"] = call("POST", "/auth/login", {"email": f"brute{sfx}@example.test", "password": "p99"}, headers={"X-Forwarded-For": "10.9.8.7"})[0]
out["weak_password_accepted"] = call("POST", "/team", {"name": "w", "email": f"weak{sfx}@example.test", "password": "12345678", "role": "florist"}, ad)[0]

# ---------- 7. Ввод ----------
out["body_25kb"] = call("POST", "/orders/parse", raw=json.dumps({"message": "a" * 25000}).encode(), token=am)[0]
out["bad_json"] = call("POST", "/orders", raw=b"{oops", token=am)[0]
out["sqli_search"] = call("GET", "/orders?date=all&q=" + urllib.parse.quote("' OR 1=1 --"), None, am)[:1]
out["sqli_search_count"] = len(call("GET", "/orders?date=all&q=" + urllib.parse.quote("' OR 1=1 --"), None, am)[1]["orders"])
out["bad_uuid"] = call("GET", "/orders/not-a-uuid", None, am)[0]
out["track_free_text"] = call("POST", "/track", {"name": "form_started", "props": {"text": "Иванова, +77011234567"}}, am)[:2]
out["track_unknown_event"] = call("POST", "/track", {"name": "anything_else"}, am)[0]
# CSV-формула в комментарии операции
call("POST", "/fin/entries", {"kind": "expense", "category": "Аренда", "amount": 1, "account": "Наличные", "note": "=HYPERLINK(\"http://evil.example\",\"Открыть\")"}, ad)
exp = call("GET", "/fin/export?from=2026-01-01&to=2026-12-31", None, ad)[1]["entries"]
out["csv_formula_stored_verbatim"] = any(e["note"].startswith("=HYPERLINK") for e in exp)

# ---------- 8. Заголовки и ошибки ----------
s, b, h = call("GET", "/health")
out["api_headers"] = {k: v for k, v in h.items() if k.lower() in ("content-security-policy", "strict-transport-security", "x-frame-options", "x-content-type-options", "referrer-policy", "permissions-policy", "server", "server-timing", "access-control-allow-origin")}
req = urllib.request.Request("http://127.0.0.1:8765/")
with urllib.request.urlopen(req) as r:
    out["html_headers"] = {k: v for k, v in r.headers.items() if k.lower() in ("content-security-policy", "strict-transport-security", "x-frame-options", "x-content-type-options", "referrer-policy", "server", "cache-control")}
out["cors_preflight"] = call("OPTIONS", "/orders", None, None, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})[0]
out["unknown_api"] = call("GET", "/nope")[:2]
out["path_traversal"] = urllib.request.urlopen("http://127.0.0.1:8765/..%2f..%2fbackend%2fapp%2fconfig.py").read()[:40].decode(errors="replace")

# ---------- 9. Демо-режим: занятие почты через демо-студию ----------
demo_dir = call("POST", "/auth/demo", {"role": "director"})[1]["token"]
squat = f"victim{sfx}@example.test"
out["demo_team_add_any_email"] = call("POST", "/team", {"name": "squat", "email": squat, "password": "Passw0rd!x", "role": "florist"}, demo_dir)[0]
out["victim_register_after_squat"] = call("POST", "/auth/register", {"studio": "Жертва", "name": "v", "email": squat, "password": "Passw0rd!x"})[:2]
out["demo_sees_team_emails"] = "email" in json.dumps(call("GET", "/team", None, demo_dir)[1])

print(json.dumps(out, ensure_ascii=False, indent=1))

# ---------- 10. Демо: отключение демо-флориста посетителем ----------
dm = call("POST", "/auth/demo", {"role": "manager"})[1]["token"]
dteam = call("GET", "/team", None, dm)[1]["users"]
dfl = [u for u in dteam if u["role"] == "florist" and u["active"]]
if dfl:
    for u in dfl:
        call("POST", f"/team/{u['id']}/active", {"active": False}, dm)
    out2 = call("POST", "/auth/demo", {"role": "florist"})[:2]
    print("DEMO_FLORIST_AFTER_DISABLE", out2[0], json.dumps(out2[1], ensure_ascii=False)[:160])
    for u in dfl:
        call("POST", f"/team/{u['id']}/active", {"active": True}, dm)
