"""Ограничение попыток входа и регистрации (RM-04).

Счётчики хранятся в PostgreSQL (таблица auth_attempts), поэтому переживают перезапуск и общие для всех процессов.
Ключи — HMAC от IP и почты: сами адреса в таблице не хранятся.
Неудачная попытка записывается после ответа с ошибкой (Ctx.on_error), в своей транзакции:
основная транзакция откатывается вместе с ошибкой 401/409, а второе соединение во время запроса не занимается.
"""
import hashlib
import hmac
import random

from .errors import ApiError

# (вид ключа, лимит, окно в секундах)
LOGIN_RULES = (("ip_email", 10, 300), ("email", 30, 900), ("ip", 50, 900))
REGISTER_RULES = (("reg_ip", 10, 3600),)
TOO_MANY_LOGIN = "Слишком много попыток входа. Подождите несколько минут."
TOO_MANY_REGISTER = "Слишком много регистраций с этого адреса. Попробуйте через час."


def key(secret: str, kind: str, value: str) -> str:
    return hmac.new(secret.encode(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:40]


def login_keys(secret: str, ip: str, email: str) -> dict[str, str]:
    return {"ip_email": key(secret, "ip_email", f"{ip}|{email}"), "email": key(secret, "email", email), "ip": key(secret, "ip", ip)}


async def check(s, keys: dict[str, str], rules, msg: str) -> None:
    """429, если хотя бы по одному ключу превышен лимит за его окно."""
    longest = max(w for _, _, w in rules)
    sel = ", ".join(f"count(*) FILTER (WHERE key = CAST(:{k} AS text) AND at > now() - make_interval(secs => {int(w)})) AS {k}"
                    for k, _, w in rules)
    row = await s.one(f"SELECT {sel} FROM auth_attempts WHERE key IN ({', '.join(f'CAST(:{k} AS text)' for k, _, _ in rules)}) "
                      f"AND at > now() - make_interval(secs => {int(longest)})", {k: keys[k] for k, _, _ in rules})
    if any(int(row[k]) >= limit for k, limit, _ in rules):
        raise ApiError(429, "too_many", msg)


async def record(db, keys) -> None:
    """Записывает попытку в отдельной транзакции (переживает откат основного запроса)."""
    async with db.session(None) as s:
        for k in keys:
            await s.run("INSERT INTO auth_attempts (key) VALUES (CAST(:k AS text))", {"k": k})
        if random.random() < 0.02:  # изредка чистим старое
            await s.run("DELETE FROM auth_attempts WHERE at < now() - interval '1 day'")


async def clear(s, keys) -> None:
    for k in keys:
        await s.run("DELETE FROM auth_attempts WHERE key = CAST(:k AS text)", {"k": k})
