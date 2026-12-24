"""Проверки устойчивости к перегрузке и злоупотреблениям — ТОЛЬКО локальный стенд, не живой сайт.
Запуск: TEST_DRIVER=asyncpg bash scripts/devserver.sh && python3 docs/audit/kit/dos_probe.py
Печатает измерения для docs/audit/RESILIENCE_AUDIT.md."""
import statistics
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8765"
assert "127.0.0.1" in BASE or "localhost" in BASE, "только локальный стенд"


def pid():
    return int(subprocess.check_output(["pgrep", "-f", "tests/server.py 8765"]).split()[0])


def rss_mb(p):
    for line in open(f"/proc/{p}/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024
    return 0


class Peak(threading.Thread):
    """Следит за пиковой памятью сервера и задержкой /api/health во время нагрузки."""
    def __init__(self, p):
        super().__init__(daemon=True); self.p, self.stop, self.peak, self.health = p, False, 0, []

    def run(self):
        while not self.stop:
            self.peak = max(self.peak, rss_mb(self.p))
            t = time.perf_counter()
            try:
                requests.get(BASE + "/api/health", timeout=30)
                self.health.append((time.perf_counter() - t) * 1000)
            except Exception:
                self.health.append(30000)
            time.sleep(0.1)


def pct(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else 0


def under_load(name, fn, n, workers):
    p = pid(); base = rss_mb(p); mon = Peak(p); mon.start()
    t0 = time.perf_counter(); lat, codes = [], {}
    def one(i):
        t = time.perf_counter(); r = fn(i); lat.append((time.perf_counter() - t) * 1000); codes[r] = codes.get(r, 0) + 1
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, range(n)))
    mon.stop = True; mon.join()
    dur = time.perf_counter() - t0
    print(f"\n## {name}\n  запросов {n}, параллельно {workers}, за {dur:.1f} с ({n / dur:.0f}/с); коды {codes}")
    print(f"  задержка p50 {pct(lat, .5):.0f} мс, p95 {pct(lat, .95):.0f} мс, max {max(lat):.0f} мс")
    print(f"  /api/health в это время: p50 {pct(mon.health, .5):.0f} мс, p95 {pct(mon.health, .95):.0f} мс, max {max(mon.health):.0f} мс")
    print(f"  память сервера: до {base:.0f} МБ, пик {mon.peak:.0f} МБ")


def token(role):
    return requests.post(BASE + "/api/auth/demo", json={"role": role}, timeout=30).json()["token"]


# 1. Большое тело запроса: сервер читает его целиком и только потом отвечает 413
p = pid(); base = rss_mb(p); mon = Peak(p); mon.start()
t = time.perf_counter()
r = requests.post(BASE + "/api/auth/login", data=b"x" * (80 * 1024 * 1024), headers={"Content-Type": "application/json"}, timeout=120)
mon.stop = True; mon.join()
print(f"## Тело 80 МБ на /api/auth/login (без входа)\n  ответ {r.status_code} через {(time.perf_counter() - t) * 1000:.0f} мс; память до {base:.0f} МБ, пик {mon.peak:.0f} МБ")

# 2. Подмена IP заголовком cf-connecting-ip: лимит «50 неудачных входов с IP за 15 минут»
def login_fixed_ip(i):
    return requests.post(BASE + "/api/auth/login", json={"email": f"nobody{i}@x.kz", "password": "wrong-password"},
                         headers={"cf-connecting-ip": "203.0.113.7"}, timeout=30).status_code
def login_rotating_ip(i):
    return requests.post(BASE + "/api/auth/login", json={"email": f"nobody{i}x@x.kz", "password": "wrong-password"},
                         headers={"cf-connecting-ip": f"198.51.{i // 250}.{i % 250}"}, timeout=30).status_code
codes = [login_fixed_ip(i) for i in range(60)]
print(f"\n## Лимит входов с одного IP: 60 попыток → 401: {codes.count(401)}, 429: {codes.count(429)}")
codes = [login_rotating_ip(i) for i in range(60)]
print(f"## Тот же поток, IP в заголовке каждый раз новый → 401: {codes.count(401)}, 429: {codes.count(429)}")

# 3. Поток входов с разными почтами и IP: каждая попытка — scrypt (≈16 МБ памяти и заметное время процессора)
under_load("Поток неудачных входов (разные почты и IP)", login_rotating_ip, 200, 32)

# 4. Регистрация студий: лимит 10 в час с IP, обходится сменой заголовка
def register(i):
    return requests.post(BASE + "/api/auth/register", json={"studio": f"Спам {i}", "name": "Бот", "email": f"spam-{uuid.uuid4().hex[:8]}@x.kz",
                                                          "password": "longpassword1"}, headers={"cf-connecting-ip": f"192.0.2.{i % 250}"}, timeout=30).status_code
codes = [register(i) for i in range(25)]
print(f"\n## Регистрация 25 студий с подменой IP → 201: {codes.count(201)}, 429: {codes.count(429)}")

# 5. Тяжёлые запросы с анонимно полученным демо-доступом (кнопка «Директор» без пароля)
dt, mt = token("director"), token("manager")
H = lambda t: {"Authorization": "Bearer " + t}
y = int(time.strftime("%Y"))
under_load("Выгрузка финансов за 3 года /api/fin/export (демо-директор)",
           lambda i: requests.get(BASE + f"/api/fin/export?from={y - 2}-01-01&to={y}-12-31", headers=H(dt), timeout=60).status_code, 150, 30)
under_load("Все заказы /api/orders?date=all (демо-менеджер)",
           lambda i: requests.get(BASE + "/api/orders?date=all", headers=H(mt), timeout=60).status_code, 300, 30)
under_load("Лента уведомлений /api/notifications (демо-менеджер)",
           lambda i: requests.get(BASE + "/api/notifications", headers=H(mt), timeout=60).status_code, 300, 30)
under_load("Разбор сообщения /api/orders/parse, 3000 символов",
           lambda i: requests.post(BASE + "/api/orders/parse", json={"message": ("Хочу 15 роз на завтра к 18:00, ул. Абая 10. " * 80)[:3000]},
                                   headers=H(mt), timeout=60).status_code, 300, 30)
# 6. Обычная работа: 60 сотрудников опрашивают доску (10 с) и колокольчик (30 с) — запросов в секунду
print("\n## Фоновый опрос: на одного открытого сотрудника 0,1 (доска) + 0,033 (колокольчик) ≈ 0,13 запроса/с;"
      " 60 сотрудников ≈ 8 запросов/с")
under_load("Опрос доски /api/orders?date=today, 8 запросов/с × 15 с",
           lambda i: (time.sleep(0), requests.get(BASE + "/api/orders?date=today", headers=H(mt), timeout=60).status_code)[1], 120, 8)
sys.exit(0)
