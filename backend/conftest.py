import os
import re
import subprocess
import tempfile
import sys
import time

import pytest
import requests

ROOT = os.path.dirname(__file__)
sys.path.insert(0, ROOT)
# Где Postgres: по умолчанию локальный кластер в /tmp/pg (см. README); в CI задаётся переменными окружения.
PGHOST = os.environ.get("PGHOST", "/tmp/pg")
PGPORT = os.environ.get("PGPORT", "54329")
PSQL_BIN = os.environ.get("PSQL_BIN", "/usr/lib/postgresql/16/bin/psql")
# под root psql запускается от имени postgres (локальная разработка), иначе — от текущего пользователя (CI)
AS_POSTGRES = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
PSQL = AS_POSTGRES + [PSQL_BIN, "-X", "-q", "-v", "ON_ERROR_STOP=1"]
PGENV = dict(os.environ, PGHOST=PGHOST, PGPORT=PGPORT)
OWNER_DSN = f"postgresql://crm_owner@/crm_test?host={PGHOST}&port={PGPORT}"


def app_psql() -> list[str]:
    """psql от имени роли приложения crm_app (RLS действует)."""
    return AS_POSTGRES + [PSQL_BIN, "-X", "-q", "-At", "-U", "crm_app", "-d", "crm_test"]


def pg(args, **kw):
    return subprocess.run(PSQL + args, env=PGENV, capture_output=True, text=True, **kw)


def reset_db():
    r = pg(["-d", "postgres", "-c", "DROP DATABASE IF EXISTS crm_test WITH (FORCE)", "-c", "CREATE DATABASE crm_test OWNER crm_owner ENCODING 'UTF8' TEMPLATE template0 LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8'"])
    assert r.returncode == 0, r.stderr
    for f in sorted(x for x in os.listdir(os.path.join(ROOT, "sql")) if re.fullmatch(r"0(?!00)\d\d_\w+\.sql", x)):
        r = pg(["-U", "crm_owner", "-d", "crm_test", "-f", os.path.join(ROOT, "sql", f)])
        assert r.returncode == 0, r.stderr


@pytest.fixture(scope="session")
def fresh_db():
    reset_db()
    return True


@pytest.fixture(scope="session")
def server(fresh_db):
    port = 8765
    # заказы Kaspi в тестах берутся из локальной заглушки (tests/test_kaspi.py), а не из настоящего Kaspi
    env = dict(PGENV, KASPI_API_URL="http://127.0.0.1:8799/shop/api/v2", DGIS_API_URL="http://127.0.0.1:8798/3.0", DGIS_API_KEY="test-2gis-key",
               RATE_LIMIT_SCALE="1000",  # лимиты запросов проверяет tests/test_rate_limits.py на своём сервере
               PHOTO_DIR=os.path.join(tempfile.gettempdir(), "lotos-test-photos"))
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "server.py"), str(port)], env=env,
                            stdout=open(os.path.join(tempfile.gettempdir(), "lotos-test-server.log"), "w"), stderr=subprocess.STDOUT)  # журнал — в файл: канал без чтения переполняется
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if requests.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    else:
        proc.kill()
        raise RuntimeError("сервер не поднялся: " + proc.stdout.read().decode())
    yield base
    proc.terminate()
    proc.wait(timeout=5)
