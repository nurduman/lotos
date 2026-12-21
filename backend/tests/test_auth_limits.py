"""RM-04: ограничение попыток входа в БД, доверенный IP, одинаковое время ответа."""
import statistics
import time
import uuid

import pytest
import requests

from tests.test_metrics import owner


def ip():
    return f"10.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"


def login(server, email, password, client_ip=None, xff=None):
    h = {}
    if client_ip:
        h["cf-connecting-ip"] = client_ip
    if xff:
        h["x-forwarded-for"] = xff
    return requests.post(server + "/api/auth/login", json={"email": email, "password": password}, headers=h, timeout=10)


@pytest.fixture(scope="module")
def account(server):
    email = f"limits-{uuid.uuid4().hex[:8]}@example.kz"
    r = requests.post(server + "/api/auth/register", json={"studio": "Лимиты", "name": "Тест", "email": email, "password": "longpassword"},
                      headers={"cf-connecting-ip": ip()}, timeout=10)
    assert r.status_code == 201, r.text
    return email


def test_pair_limit_and_spoofed_xff_does_not_help(server, account):
    a = ip()
    codes = [login(server, account, "wrong", a).status_code for _ in range(10)]
    assert codes == [401] * 10
    # 11-я попытка — 429, даже с верным паролем и с подставленным первым адресом X-Forwarded-For
    assert login(server, account, "longpassword", a, xff="1.2.3.4").status_code == 429
    # с другого адреса вход работает и сбрасывает счётчик пары для этого адреса
    assert login(server, account, "longpassword", ip()).status_code == 200


def test_email_limit_across_many_ips(server):
    victim = f"victim-{uuid.uuid4().hex[:8]}@example.kz"  # почты может и не быть — лимит всё равно действует
    codes = [login(server, victim, "guess", ip()).status_code for _ in range(30)]
    assert codes == [401] * 30
    assert login(server, victim, "guess", ip()).status_code == 429


def test_ip_limit_across_many_emails(server):
    a = ip()
    codes = [login(server, f"spray-{i}-{uuid.uuid4().hex[:6]}@example.kz", "guess", a).status_code for i in range(50)]
    assert codes == [401] * 50
    assert login(server, f"spray-x-{uuid.uuid4().hex[:6]}@example.kz", "guess", a).status_code == 429


def test_counters_live_in_db_without_plain_emails(server):
    email = f"stored-{uuid.uuid4().hex[:8]}@example.kz"
    login(server, email, "wrong", ip())
    assert int(owner("SELECT count(*) FROM auth_attempts")) > 0
    assert owner(f"SELECT count(*) FROM auth_attempts WHERE key LIKE '%{email.split('@')[0]}%'") == "0"


def test_unknown_email_takes_as_long_as_known(server, account):
    def med(email):
        ts = []
        for _ in range(5):
            t = time.perf_counter()
            login(server, email, "wrong-password", ip())
            ts.append(time.perf_counter() - t)
        return statistics.median(ts)
    known, unknown = med(account), med(f"nobody-{uuid.uuid4().hex[:8]}@example.kz")
    assert unknown > known * 0.5, (known, unknown)
