"""Задержка API на ЛОКАЛЬНОМ стенде: 3 объёма данных × ~22 маршрута × N последовательных вызовов."""
import json, urllib.request, urllib.parse, time, statistics, gzip, random, datetime, sys

BASE = "http://127.0.0.1:8765/api"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 20


def call(m, p, b=None, t=None):
    r = urllib.request.Request(BASE + p, method=m, data=None if b is None else json.dumps(b).encode(),
                               headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + t} if t else {})})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=60) as x:
            body = x.read(); st = x.status; h = x.headers
    except urllib.error.HTTPError as e:
        body = e.read(); st = e.code; h = e.headers
    total = (time.perf_counter() - t0) * 1000
    srv = h.get("Server-Timing", "app;dur=0").split("dur=")[-1]
    return st, total, float(srv or 0), body


def pct(v, p):
    v = sorted(v); k = max(0, min(len(v) - 1, round(p / 100 * (len(v) - 1))))
    return v[k]


tokens = {"demo (276 зак.)": call("POST", "/auth/demo", {"role": "director"})[3],
          "10 000 зак.": call("POST", "/auth/login", {"email": "t10k@example.test", "password": "Passw0rd!x"})[3],
          "100 000 зак.": call("POST", "/auth/login", {"email": "t100k@example.test", "password": "Passw0rd!x"})[3]}
tokens = {k: json.loads(v)["token"] for k, v in tokens.items()}
year = datetime.date.today().year
results = {}
for label, tok in tokens.items():
    some = json.loads(call("GET", "/orders?date=all", None, tok)[3])["orders"]
    oid = some[len(some) // 2]["id"]
    cid = json.loads(call("GET", "/clients", None, tok)[3])["clients"][0]["id"]
    eps = [("GET", "/me", None), ("GET", "/orders?date=today", None), ("GET", "/orders?date=all", None), ("GET", "/orders?date=all&q=" + urllib.parse.quote("Абая 12"), None),
           ("GET", "/orders?date=today&changed=1", None), ("GET", f"/orders/{oid}", None), ("GET", "/clients", None),
           ("GET", "/clients?q=" + urllib.parse.quote("Клиент 1"), None), ("GET", f"/clients/{cid}", None), ("GET", "/events", None),
           ("GET", "/stock", None), ("GET", "/stock/moves", None), ("GET", "/fin/overview", None), ("GET", "/fin/entries", None),
           ("GET", "/fin/payroll", None), ("GET", "/fin/taxes", None), ("GET", f"/fin/report?year={year}", None),
           ("GET", f"/fin/export?from={year}-01-01&to={year}-12-31", None),
           ("POST", "/orders/parse", {"message": "Здравствуйте! Нужен букет из 15 красных роз завтра к 6 вечера на Абая 10 кв 5, открытка: С днём рождения! +7 701 123 45 67"}),
           ("POST", "/orders/check-duplicates", {"name": "Анна", "phone": "+77011234567", "addr": "ул. Абая 10", "due_date": datetime.date.today().isoformat(), "due_time": "18:00"}),
           ("POST", "/orders", "create")]
    res = {}
    for m, p, b in eps:
        tot, srv, size, codes = [], [], 0, set()
        for i in range(N):
            body = b
            if b == "create":
                body = {"name": f"Перф {i}", "phone": f"+7708{random.randint(1000000, 9999999)}", "addr": f"мкр. Перф {random.randint(1, 10**9)}",
                        "due_date": (datetime.date.today() + datetime.timedelta(days=random.randint(1, 30))).isoformat(), "due_time": "14:00", "items": "Розы", "price": 9000}
            st, t, s, raw = call(m, p, body, tok)
            tot.append(t); srv.append(s); size = len(raw); codes.add(st)
        name = f"{m} {p.split('?')[0] if 'q=' not in p else p.split('&q=')[0] + '&q=…'}" + ("" if "?" not in p or "q=" in p else "?" + p.split("?")[1].split("&from")[0])
        name = name.replace(oid, "{id}").replace(cid, "{id}")
        res[name] = {"p50": round(pct(tot, 50), 1), "p95": round(pct(tot, 95), 1), "srv_p50": pct(srv, 50), "srv_p95": pct(srv, 95),
                     "kb": round(size / 1024, 1), "gz_kb": round(len(gzip.compress(raw)) / 1024, 1), "codes": sorted(codes)}
        print(label, name, res[name], flush=True)
    results[label] = res
json.dump(results, open("perf_api.json", "w"), ensure_ascii=False, indent=1)
