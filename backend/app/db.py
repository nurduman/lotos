"""Слой доступа к БД.

Единый интерфейс Session: fetch / one / run. Все параметры передаются как текст и приводятся
к нужному типу в самом SQL (CAST(:p AS text)::date), поэтому драйвер не влияет на типы.
Результаты всегда приходят как JSON, поэтому форма данных одинакова в любом драйвере.
"""
import contextlib
import os
import json
import re

from .errors import Conflict, DbUnavailable


def wrap_fetch(sql: str) -> str:
    return f"WITH q AS ({sql}) SELECT coalesce(jsonb_agg(to_jsonb(q)), '[]'::jsonb)::text AS j FROM q"


def encode_params(params: dict | None) -> dict:
    out = {}
    for k, v in (params or {}).items():
        if v is None:
            out[k] = None
        elif isinstance(v, (dict, list)):
            out[k] = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, bool):
            out[k] = "true" if v else "false"
        else:
            out[k] = str(v)
    return out


class Session:
    async def _exec(self, sql: str, params: dict) -> str | None:  # возвращает текст первой колонки первой строки
        raise NotImplementedError

    async def fetch(self, sql: str, params: dict | None = None) -> list[dict]:
        txt = await self._exec(wrap_fetch(sql), encode_params(params))
        return json.loads(txt or "[]")

    async def one(self, sql: str, params: dict | None = None) -> dict | None:
        rows = await self.fetch(sql, params)
        return rows[0] if rows else None

    async def run(self, sql: str, params: dict | None = None) -> None:
        await self._exec(sql, encode_params(params))


class Database:
    def session(self, tenant_id: str | None):
        raise NotImplementedError

    async def close(self) -> None:
        pass


# ---------------- боевой драйвер: SQLAlchemy 2.0 async + asyncpg ----------------
class _SaSession(Session):
    def __init__(self, conn, text):
        self.conn, self.text = conn, text

    async def _exec(self, sql, params):
        from sqlalchemy.exc import DBAPIError, IntegrityError
        try:
            res = await self.conn.execute(self.text(sql), params)
            if res.returns_rows:
                row = res.first()
                return row[0] if row else None
            return None
        except IntegrityError as e:
            raise Conflict(str(e.orig)) from e
        except DBAPIError as e:
            # ошибки БД (таймаут, обрыв, отказ в доступе) — для пользователя это «сервис недоступен»
            raise DbUnavailable(str(e.orig)) from e


STATEMENT_TIMEOUT_MS = os.environ.get("STATEMENT_TIMEOUT_MS", "8000")


class SaDatabase(Database):
    def __init__(self, url: str):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://"):]
        # параметры ssl в url (sslmode=...) asyncpg не понимает — убираем, SSL включается через ?ssl=require
        url = re.sub(r"[?&]sslmode=[^&]*", "", url)
        self._text = text
        # statement_timeout: зависший или слишком тяжёлый запрос не держит соединение из пула (RESILIENCE_AUDIT R8);
        # idle_in_transaction: оборванная на полпути транзакция не держит блокировки
        self.engine = create_async_engine(url, pool_size=8, max_overflow=8, pool_pre_ping=True, pool_timeout=8, pool_recycle=1800,
                                          connect_args={"server_settings": {"statement_timeout": STATEMENT_TIMEOUT_MS,
                                                                             "idle_in_transaction_session_timeout": "20000"}})

    @contextlib.asynccontextmanager
    async def session(self, tenant_id):
        from sqlalchemy.exc import DBAPIError, InterfaceError
        try:
            async with self.engine.connect() as conn:
                async with conn.begin():
                    if tenant_id:
                        await conn.execute(self._text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant_id})
                    yield _SaSession(conn, self._text)
        except (DBAPIError, InterfaceError, OSError) as e:
            raise DbUnavailable(str(e)) from e

    async def close(self):
        await self.engine.dispose()
