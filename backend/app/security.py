import base64
import hashlib
import hmac
import os
import time

import jwt


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${_b64(salt)}${_b64(dk)}"


# Хеш случайного пароля: с ним сверяемся, когда почты нет, чтобы время ответа было одинаковым
DUMMY_HASH = hash_password(os.urandom(16).hex())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, dk = stored.split("$")
        if scheme != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return hmac.compare_digest(calc, _unb64(dk))
    except Exception:
        return False


def make_token(secret: str, user_id: str, tenant_id: str, ttl_hours: int, demo: bool = False, pw_ver: int = 0) -> str:
    now = int(time.time())
    claims = {"sub": user_id, "tid": tenant_id, "iat": now, "exp": now + ttl_hours * 3600}
    if pw_ver:
        claims["pv"] = int(pw_ver)  # номер пароля: после смены или сброса прежние входы не принимаются
    if demo:
        claims["demo"] = True  # общий демо-доступ: свои, более строгие лимиты запросов
    return jwt.encode(claims, secret, algorithm="HS256")


def read_token(secret: str, token: str) -> dict | None:
    try:
        return jwt.decode(token, secret, algorithms=["HS256"])
    except Exception:
        return None
