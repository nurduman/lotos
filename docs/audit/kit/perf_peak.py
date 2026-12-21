"""Пиковый день на ЛОКАЛЬНОМ стенде: M менеджеров создают и правят заказы, F флористов/досок опрашивают список.
Запуск: python3 peak.py <tenant_email> <managers> <pollers> <seconds>"""
import json, urllib.request, time, random, datetime, threading, sys, statistics

BASE = "http://127.0.0.1:8765/api"
email, M, F, DUR = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])


def call(m, p, b=None, t=None):
    r = urllib.request.Request(BASE + p, method=m, data=None if b is None else json.dumps(b).encode(),
                               headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + t} if t else {})})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=60) as x:
            body = x.read(); st = x.status
    except urllib.error.HTTPError as e:
        body = e.read(); st = e.code
    except Exception as e:
        body = b"{}"; st = 0
    return st, (time.perf_counter() - t0) * 1000, body


tok = json.loads(call("POST", "/auth/login", {"email": email, "password": "Passw0rd!x"})[2])["token"]
lat = {"create": [], "patch": [], "poll": []}
codes = {"create": {}, "patch": {}, "poll": {}}
lock = threading.Lock()
stop = time.time() + DUR
today = datetime.date.today()


def rec(kind, st, ms):
    with lock:
        lat[kind].append(ms); codes[kind][st] = codes[kind].get(st, 0) + 1


def manager(i):
    while time.time() < stop:
        body = {"name": f"Пик {i}", "phone": f"+7709{random.randint(1000000, 9999999)}", "addr": f"ул. Пиковая {random.randint(1, 10**9)}",
                "due_date": today.isoformat(), "due_time": f"{random.randint(9, 21):02d}:{random.choice(['00', '30'])}", "items": "Розы 15 шт", "price": 15000, "send": True}
        st, ms, b = call("POST", "/orders", body, tok); rec("create", st, ms)
        if st == 201:
            oid = json.loads(b)["order"]["id"]
            st, ms, _ = call("PATCH", f"/orders/{oid}", {"comment": "Позвонить заранее", "notify": True}, tok); rec("patch", st, ms)
        time.sleep(random.uniform(0.5, 1.5))  # менеджер думает


def poller(i):
    while time.time() < stop:
        st, ms, _ = call("GET", "/orders?date=today", None, tok); rec("poll", st, ms)
        time.sleep(10)  # как startPoll


ts = [threading.Thread(target=manager, args=(i,)) for i in range(M)] + [threading.Thread(target=poller, args=(i,)) for i in range(F)]
[t.start() for t in ts]; [t.join() for t in ts]


def pct(v, p):
    v = sorted(v); return round(v[max(0, min(len(v) - 1, round(p / 100 * (len(v) - 1))))], 1) if v else None


print(json.dumps({k: {"n": len(v), "rps": round(len(v) / DUR, 2), "p50": pct(v, 50), "p95": pct(v, 95), "p99": pct(v, 99), "max": pct(v, 100), "codes": codes[k]} for k, v in lat.items()}, ensure_ascii=False))
