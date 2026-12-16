"""Сборка адреса БД для роли приложения из адреса владельца (для Render и подобных)."""
from urllib.parse import urlsplit, quote


def app_url_from_owner(owner_url: str, app_password: str, role: str = "crm_app") -> str:
    u = urlsplit(owner_url)
    host = u.hostname or ""
    port = f":{u.port}" if u.port else ""
    return f"postgresql+asyncpg://{role}:{quote(app_password, safe='')}@{host}{port}{u.path}"
