"""Тестовый драйвер: тот же интерфейс Session, но запросы идут в настоящий Postgres через psql.

Нужен потому, что в среде разработки нет Python-драйвера для Postgres. Логика SQL, RLS и ограничения
проверяются настоящим сервером; отличается только транспорт.
"""
import asyncio
import contextlib
import os
import re
import subprocess

from app.db import Database, Session
from app.errors import Conflict, DbUnavailable

PSQL = os.environ.get("PSQL_BIN", "/usr/lib/postgresql/16/bin/psql")
END = "<<END-OF-RESULT>>"


def literal(v) -> str:
    if v is None:
        return "NULL"
    return "'" + str(v).replace("'", "''") + "'"


def bind(sql: str, params: dict) -> str:
    def rep(m):
        k = m.group(1)
        if k not in params:
            raise KeyError(f"нет параметра :{k}")
        return literal(params[k])
    return re.sub(r"(?<![:\w]):([a-zA-Z_][a-zA-Z0-9_]*)", rep, sql)


class PsqlProc:
    def __init__(self, user, dbname, host, port):
        env = dict(os.environ, PGHOST=host, PGPORT=str(port), PGCLIENTENCODING="UTF8")
        cmd = [PSQL, "-X", "-q", "-At", "-U", user, "-d", dbname]
        if os.geteuid() == 0:
            cmd = ["runuser", "-u", "postgres", "--"] + cmd
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        os.set_blocking(self.p.stderr.fileno(), False)

    def run(self, sql: str) -> tuple[str, str]:
        self.p.stdin.write((sql.rstrip().rstrip(";") + ";\n").encode() + f"\\echo {END}\n".encode())
        self.p.stdin.flush()
        out = []
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise DbUnavailable("psql завершился")
            line = line.decode().rstrip("\n")
            if line == END:
                break
            out.append(line)
        try:
            err = (self.p.stderr.read() or b"").decode()
        except Exception:
            err = ""
        return "\n".join(out), err

    def close(self):
        with contextlib.suppress(Exception):
            self.p.stdin.close()
            self.p.wait(timeout=3)


class _PsqlSession(Session):
    def __init__(self, proc: PsqlProc):
        self.proc = proc
        self.failed = None

    async def _exec(self, sql, params):
        out, err = await asyncio.to_thread(self.proc.run, bind(sql, params))
        if "ERROR:" in err:
            if re.search(r"duplicate key|violates (check|foreign key|unique|not-null)|row-level security", err):
                self.failed = Conflict(err.strip())
            else:
                self.failed = DbUnavailable(err.strip())
            raise self.failed
        return out or None


class PsqlDatabase(Database):
    def __init__(self, user="crm_app", dbname="crm_test", host=None, port=None, pool=4):
        host = host or os.environ.get("PGHOST", "/tmp/pg")
        port = port or int(os.environ.get("PGPORT", "54329"))
        self.args = (user, dbname, host, port)
        self.free: asyncio.Queue = asyncio.Queue()
        self.size = pool
        self.created = 0
        self.all = []

    async def _acquire(self) -> PsqlProc:
        if self.free.empty() and self.created < self.size:
            self.created += 1
            proc = await asyncio.to_thread(PsqlProc, *self.args)
            self.all.append(proc)
            return proc
        proc = await self.free.get()
        if proc.p.poll() is not None:  # psql закрыли (сервер завершает долго простаивающие соединения) — берём новый
            proc.close()
            self.all.remove(proc)
            proc = await asyncio.to_thread(PsqlProc, *self.args)
            self.all.append(proc)
        return proc

    @contextlib.asynccontextmanager
    async def session(self, tenant_id):
        proc = await self._acquire()
        try:
            await asyncio.to_thread(proc.run, "BEGIN")
        except (DbUnavailable, BrokenPipeError):
            # соединение оборвали (tests/test_rls.py пересоздаёт базу) — открываем новое и повторяем
            proc.close()
            self.all.remove(proc)
            proc = await asyncio.to_thread(PsqlProc, *self.args)
            self.all.append(proc)
            await asyncio.to_thread(proc.run, "BEGIN")
        s = _PsqlSession(proc)
        try:
            await asyncio.to_thread(proc.run, "SET LOCAL statement_timeout = '5s'")
            if tenant_id:
                await asyncio.to_thread(proc.run, f"SELECT set_config('app.tenant_id', {literal(tenant_id)}, true)")
            yield s
            await asyncio.to_thread(proc.run, "COMMIT")
        except BaseException:
            await asyncio.to_thread(proc.run, "ROLLBACK")
            raise
        finally:
            self.free.put_nowait(proc)

    async def close(self):
        for p in self.all:
            p.close()
