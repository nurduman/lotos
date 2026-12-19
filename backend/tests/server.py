"""Запускает приложение на настоящем Postgres через psql-драйвер (для e2e и smoke-тестов)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import uvicorn

from app.config import Settings
from app.web import build_app
from tests.psql_db import PsqlDatabase

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    s = Settings(jwt_secret="test-secret-test-secret-test-secret", demo_mode=True)
    s.static_dir = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
    # TEST_DRIVER=asyncpg — тот же драйвер, что в продакшене (SQLAlchemy + asyncpg); по умолчанию psql
    if os.environ.get("TEST_DRIVER") == "asyncpg":
        from app.db import SaDatabase
        db = SaDatabase(f"postgresql+asyncpg://crm_app:x@/crm_test?host={os.environ.get('PGHOST', '/tmp/pg')}&port={os.environ.get('PGPORT', '54329')}")
    else:
        db = PsqlDatabase(pool=4)
    uvicorn.run(build_app(db, s), host="127.0.0.1", port=port, log_level="warning")
