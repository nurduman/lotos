import os
import subprocess
import sys
import time

import pytest
import requests

ROOT = os.path.dirname(__file__)
sys.path.insert(0, ROOT)
PSQL = ["runuser", "-u", "postgres", "--", "/usr/lib/postgresql/16/bin/psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"]
PGENV = dict(os.environ, PGHOST="/tmp/pg", PGPORT="54329")


def pg(args, **kw):
    return subprocess.run(PSQL + args, env=PGENV, capture_output=True, text=True, **kw)


def reset_db():
    r = pg(["-d", "postgres", "-c", "DROP DATABASE IF EXISTS crm_test WITH (FORCE)", "-c", "CREATE DATABASE crm_test OWNER crm_owner ENCODING 'UTF8' TEMPLATE template0 LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8'"])
    assert r.returncode == 0, r.stderr
    for f in ("001_init.sql", "002_finance.sql", "003_metrics.sql"):
        r = pg(["-U", "crm_owner", "-d", "crm_test", "-f", os.path.join(ROOT, "sql", f)])
        assert r.returncode == 0, r.stderr


@pytest.fixture(scope="session")
def fresh_db():
    reset_db()
    return True


@pytest.fixture(scope="session")
def server(fresh_db):
    port = 8765
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "server.py"), str(port)], env=PGENV,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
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
