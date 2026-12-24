"""Защита от перегрузки (docs/audit/RESILIENCE_AUDIT.md): общий ограничитель запросов, размер тела, бюджет 2GIS.
Интеграционные проверки — на отдельном сервере с рабочими лимитами (RATE_LIMIT_SCALE=1); общий тестовый сервер их ослабляет."""
import os
import socket
import subprocess
import sys
import time
import uuid

import pytest
import requests

from app import handlers_addr
from app.ratelimit import ALL_ORDERS_COST, ANON, DEMO, USER, Limiter, cost
from conftest import PGENV, ROOT
from tests.test_api import Client, new_studio

PORT = 8766


class Clock:
    def __init__(self, t=1_000_020.0):
        self.t = t

    def __call__(self):
        return self.t


# ---------- ограничитель без сервера ----------
def test_limiter_window_and_rollback():
    clk = Clock()
    lim = Limiter(1.0, clk)
    k = [("u", 10)]
    assert all(lim.check(k, 1) == 0 for _ in range(10))
    wait = lim.check(k, 1)
    assert 1 <= wait <= 60
    clk.t += 41  # та же минута: лимит исчерпан — отказ
    assert lim.check(k, 1) > 0
    clk.t += 49  # середина следующей минуты: половина прошлой «утекла» — около 5 запросов можно
    assert 4 <= sum(lim.check(k, 1) == 0 for _ in range(10)) <= 6
    clk.t += 120  # через две минуты — всё свободно
    assert all(lim.check(k, 1) == 0 for _ in range(10))
    # отказ по одному ключу не тратит лимит другого
    lim2 = Limiter(1.0, Clock())
    assert lim2.check([("a", 100), ("b", 1)], 1) == 0
    assert lim2.check([("a", 100), ("b", 1)], 1) > 0
    assert lim2._b["a"][1] == 1  # второй (отказанный) запрос не списан с «a»
    # множитель
    lim3 = Limiter(2.0, Clock())
    assert sum(lim3.check([("x", 5)], 1) == 0 for _ in range(12)) == 10


def test_costs_and_keys():
    assert cost("GET", "/api/health", {}) == 0
    assert cost("GET", "/api/orders", {"date": "all"}) == ALL_ORDERS_COST
    assert cost("GET", "/api/orders", {"date": "today"}) == 1
    assert cost("GET", "/api/fin/export", {}) == 10
    lim = Limiter()
    assert lim.keys(None, "1.2.3.4") == [("anon|1.2.3.4", ANON)]
    assert lim.keys({"sub": "u1"}, "1.2.3.4")[0] == ("user|u1", USER)
    assert lim.keys({"sub": "u1", "demo": True}, "1.2.3.4")[0] == ("demo|u1|1.2.3.4", DEMO)


def test_2gis_daily_budget_and_demo(monkeypatch):
    monkeypatch.setenv("DGIS_DAILY_BUDGET", "5")
    handlers_addr._day.update(day="", all=0, demo=0)
    handlers_addr._calls.clear()
    assert [handlers_addr._allow(f"t{i}") for i in range(5)] == [""] * 5
    assert handlers_addr._allow("t-new") == "day"  # потолок общий на ключ, новая студия не помогает
    monkeypatch.setenv("DGIS_DAILY_BUDGET", "1000")
    assert [handlers_addr._allow("demo", demo=True) for _ in range(handlers_addr.DEMO_RATE)] == [""] * handlers_addr.DEMO_RATE
    assert handlers_addr._allow("demo", demo=True) == "minute"
    handlers_addr._day.update(demo=handlers_addr.DEMO_DAILY)
    handlers_addr._calls.clear()
    assert handlers_addr._allow("demo", demo=True) == "day"
    assert handlers_addr._allow("real") == ""  # обычные студии не страдают от исчерпанного демо
    handlers_addr._day.update(day="", all=0, demo=0)
    handlers_addr._calls.clear()


# ---------- сервер с рабочими лимитами ----------
@pytest.fixture(scope="module")
def strict(fresh_db):
    env = dict(PGENV, RATE_LIMIT_SCALE="1", TEST_DRIVER="asyncpg")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "server.py"), str(PORT)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{PORT}"
    for _ in range(120):
        try:
            if requests.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    else:
        proc.kill()
        raise RuntimeError("сервер не поднялся: " + proc.stdout.read().decode())
    yield base, proc.pid
    proc.terminate()
    proc.wait(timeout=5)


def ip():
    return f"10.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"


def demo_token(base, role, addr):
    r = requests.post(base + "/api/auth/demo", json={"role": role}, headers={"cf-connecting-ip": addr}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_anonymous_limited_by_ip_health_free(strict):
    base, _ = strict
    a = ip()
    codes = [requests.post(base + "/api/auth/demo", json={"role": "nobody"}, headers={"cf-connecting-ip": a}, timeout=10).status_code
             for _ in range(ANON + 1)]
    assert codes[:ANON] == [422] * ANON and codes[-1] == 429
    r = requests.post(base + "/api/auth/demo", json={"role": "nobody"}, headers={"cf-connecting-ip": a}, timeout=10)
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 60
    assert "Слишком много запросов" in r.json()["error"]["message"] and r.json()["error"]["retry_after"] >= 1
    # другой адрес не задет; проверка доступности не ограничивается
    assert requests.post(base + "/api/auth/demo", json={"role": "nobody"}, headers={"cf-connecting-ip": ip()}).status_code == 422
    assert all(requests.get(base + "/api/health", headers={"cf-connecting-ip": a}).status_code == 200 for _ in range(80))


def test_demo_heavy_requests_cost_more(strict):
    base, _ = strict
    a = ip()
    tok = demo_token(base, "manager", a)
    h = {"Authorization": "Bearer " + tok, "cf-connecting-ip": a}
    n = DEMO // ALL_ORDERS_COST
    codes = [requests.get(base + "/api/orders", params={"date": "all"}, headers=h, timeout=30).status_code for _ in range(n + 1)]
    assert codes[:n] == [200] * n and codes[-1] == 429
    # тот же демо-доступ с другого адреса — свой счётчик (тестировщиков много, аккаунт общий)
    b = ip()
    assert requests.get(base + "/api/orders", params={"date": "today"}, headers={**h, "cf-connecting-ip": b}).status_code == 200


def test_user_limit_per_account(strict):
    base, _ = strict
    boss = new_studio(base)
    h = {"Authorization": "Bearer " + boss.token, "cf-connecting-ip": ip()}
    codes = [requests.get(base + "/api/notifications/count", headers=h, timeout=10).status_code for _ in range(USER + 1)]
    assert codes.count(200) == USER and codes[-1] == 429
    # смена адреса не помогает: лимит — на сотрудника
    assert requests.get(base + "/api/notifications/count", headers={**h, "cf-connecting-ip": ip()}).status_code == 429
    # коллега из той же студии работает
    other = new_studio(base)
    assert Client(base, other.token).get("/api/notifications/count").status_code == 200


def _rss(pid):
    for line in open(f"/proc/{pid}/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) // 1024
    return 0


def test_big_body_rejected_without_reading(strict):
    base, pid = strict
    # заявленный размер 100 МБ — отказ сразу, тело не читается
    with socket.create_connection(("127.0.0.1", PORT), timeout=10) as s:
        s.sendall(b"POST /api/auth/login HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 104857600\r\n\r\n{")
        t = time.perf_counter()
        reply = s.recv(4096).decode(errors="replace")
        assert reply.startswith("HTTP/1.1 413") and time.perf_counter() - t < 2, reply[:200]
    # без Content-Length (поток частями) — отказ, как только превышен предел; память сервера не растёт на объём тела
    before = _rss(pid)

    def chunks():
        for _ in range(80):
            yield b"x" * (1024 * 1024)
    try:
        r = requests.post(base + "/api/auth/login", data=chunks(), headers={"Content-Type": "application/json", "cf-connecting-ip": ip()}, timeout=30)
        assert r.status_code == 413
    except requests.exceptions.ConnectionError:
        pass  # сервер может закрыть соединение, не дочитав поток, — это тоже отказ
    assert _rss(pid) - before < 30, (before, _rss(pid))
    # обычный запрос после этого работает
    assert requests.post(base + "/api/auth/demo", json={"role": "manager"}, headers={"cf-connecting-ip": ip()}).status_code == 200


def test_statement_timeout_on_production_driver(fresh_db):
    """Рабочий драйвер ставит предельное время запроса: тяжёлый запрос прерывается, а не держит соединение."""
    import asyncio
    from app.db import SaDatabase
    from app.errors import DbUnavailable
    os.environ.setdefault("PGHOST", "/tmp/pg")

    async def run():
        db = SaDatabase(f"postgresql+asyncpg://crm_app:x@/crm_test?host={PGENV['PGHOST']}&port={PGENV['PGPORT']}")
        try:
            async with db.session(None) as s:
                assert (await s.one("SELECT current_setting('statement_timeout') AS t"))["t"] == "5s"
            t = time.perf_counter()
            with pytest.raises(DbUnavailable):
                async with db.session(None) as s:
                    await s.run("SET LOCAL statement_timeout = '300ms'")
                    await s.one("SELECT pg_sleep(5) AS x")
            assert time.perf_counter() - t < 3
        finally:
            await db.close()
    asyncio.run(run())
