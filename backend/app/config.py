import os
from dataclasses import dataclass, field


def _bool(v: str | None, default: bool) -> bool:
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", ""))
    jwt_secret: str = field(default_factory=lambda: os.environ.get("JWT_SECRET", ""))
    demo_mode: bool = field(default_factory=lambda: _bool(os.environ.get("DEMO_MODE"), True))
    tz_offset_hours: int = field(default_factory=lambda: int(os.environ.get("TZ_OFFSET_HOURS", "5")))  # Казахстан: UTC+5
    token_ttl_hours: int = field(default_factory=lambda: int(os.environ.get("TOKEN_TTL_HOURS", str(24 * 14))))
    # Заголовок с настоящим IP клиента, который выставляет доверенный прокси (Render работает за Cloudflare).
    # Пусто — брать последний адрес из X-Forwarded-For (его добавляет ближайший прокси), иначе адрес соединения.
    client_ip_header: str = field(default_factory=lambda: os.environ.get("CLIENT_IP_HEADER", "cf-connecting-ip").strip().lower())
    # множитель всех лимитов ratelimit.py (тестовые серверы ставят большой, чтобы наборы тестов не упирались в лимиты)
    rate_limit_scale: float = field(default_factory=lambda: float(os.environ.get("RATE_LIMIT_SCALE", "1")))
    # папка для фото букетов (том на своём сервере); пусто — фото выключены (на Render диск временный)
    photo_dir: str = field(default_factory=lambda: os.environ.get("PHOTO_DIR", "").strip())
    static_dir: str = field(default_factory=lambda: os.environ.get(
        "STATIC_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "frontend")))

    def __post_init__(self) -> None:
        # Если DATABASE_URL не задан, собираем его из адреса владельца и пароля роли приложения
        if not self.database_url and os.environ.get("MIGRATE_DATABASE_URL") and os.environ.get("APP_DB_PASSWORD"):
            from .dburl import app_url_from_owner
            self.database_url = app_url_from_owner(os.environ["MIGRATE_DATABASE_URL"], os.environ["APP_DB_PASSWORD"])

    def validate(self) -> None:
        if len(self.jwt_secret) < 24:
            raise RuntimeError("JWT_SECRET должен быть не короче 24 символов")
