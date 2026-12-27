"""HTTP-слой на Starlette (на нём построен FastAPI): маршруты, авторизация, ошибки, статика."""
import contextlib
import json
import logging
import mimetypes
import os
import time

from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route as SRoute

from . import repo
from .config import Settings
from .db import Database
from .errors import ApiError, Conflict, DbUnavailable
from . import handlers_fin  # noqa: F401 — регистрирует маршруты /api/fin
from . import handlers_int  # noqa: F401 — регистрирует маршруты /api/integrations
from . import handlers_addr  # noqa: F401 — регистрирует маршруты /api/address
from . import handlers_profiles  # noqa: F401 — регистрирует маршруты профилей клиентов
from . import handlers_loyalty  # noqa: F401 — скидки и бонусы
from . import handlers_notify  # noqa: F401 — уведомления и «Что нового»
from . import handlers_cash  # noqa: F401 — касса: поступления и сверка
from . import handlers_photos  # noqa: F401 — фото готового букета
from . import handlers_branches  # noqa: F401 — несколько точек студии
from . import handlers_services  # noqa: F401 — справочник услуг
from . import handlers_onboarding  # noqa: F401 — первые шаги, приглашения, пароли
from .handlers import ROUTES, Ctx
from .ratelimit import Limiter, cost
from .security import read_token

MAX_BODY = 20_000  # байт: заказ с длинной перепиской и открыткой укладывается с запасом

log = logging.getLogger("crm")


def _err(status: int, code: str, message: str, fields=None, extra=None) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "fields": fields or {}, **(extra or {})}}
    return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def client_ip(request: Request, settings: Settings) -> str:
    """IP клиента для ограничения попыток. Первый адрес X-Forwarded-For клиент может подставить сам,
    поэтому берём заголовок доверенного прокси или последний адрес цепочки (его дописал ближайший прокси)."""
    if settings.client_ip_header:
        v = request.headers.get(settings.client_ip_header, "").strip()
        if v:
            return v[:64]
    xff = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if xff:
        return xff[-1][:64]
    return request.client.host if request.client else ""


async def _read_body(request: Request, limit: int = MAX_BODY) -> bytes | None:
    """Тело не больше MAX_BODY. Отказ — по заголовку Content-Length до чтения или как только поток превысит предел:
    огромное тело не попадает в память (RESILIENCE_AUDIT R1)."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > limit:
                return None
        except ValueError:
            return None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _make_endpoint(r, db: Database, settings: Settings, limiter: Limiter):
    async def endpoint(request: Request):
        t0 = time.perf_counter()
        ctx = None
        try:
            claims = None
            if r.auth:
                h = request.headers.get("authorization", "")
                claims = read_token(settings.jwt_secret, h[7:]) if h.lower().startswith("bearer ") else None
                if not claims:
                    return _err(401, "unauthorized", "Войдите заново")
            ip = client_ip(request, settings)
            # общий ограничитель — до чтения тела и до базы: лишний запрос почти ничего не стоит серверу
            wait = limiter.check(limiter.keys(claims, ip), cost(request.method, r.path, request.query_params))
            if wait:
                resp = _err(429, "rate_limited", f"Слишком много запросов. Подождите {wait} с и повторите.", extra={"retry_after": wait})
                resp.headers["Retry-After"] = str(wait)
                return resp
            body = {}
            if request.method in ("POST", "PATCH", "PUT"):
                raw = await _read_body(request, r.raw or MAX_BODY)
                if raw is None:
                    return _err(413, "too_large", "Слишком большой файл" if r.raw else "Слишком большой запрос")
                if r.raw:
                    body = {"_raw": raw, "_ctype": request.headers.get("content-type", "")}
                elif raw:
                    try:
                        body = json.loads(raw)
                    except Exception:
                        return _err(400, "bad_json", "Не удалось прочитать запрос")
                    if not isinstance(body, dict):
                        return _err(400, "bad_json", "Не удалось прочитать запрос")
            async with db.session(claims["tid"] if claims else None) as s:
                user = None
                if claims:
                    u = await repo.current_user(s, claims["sub"])
                    if not u or not u["active"] or int(claims.get("pv") or 0) != int(u.get("pw_ver") or 0):
                        return _err(401, "unauthorized", "Войдите заново")  # сотрудник отключён или пароль сменили
                    u = dict(u)
                    # совмещение ролей: менеджер или директор с отметкой «флорист» может и собирать букеты
                    u["roles"] = [u["role"]] + (["florist"] if u.get("also_florist") and u["role"] != "florist" else [])
                    if r.roles and not set(u["roles"]) & set(r.roles):
                        return _err(403, "forbidden", "Это действие недоступно для вашей роли")
                    user = u
                    if request.method != "GET":  # кто принял оплату — для записи поступления (sql/015_cash.sql)
                        await s.run("SELECT set_config('app.user_id', :u, true), set_config('app.user_name', :n, true)",
                                    {"u": u["id"], "n": u["name"]})
                ctx = Ctx(s=s, settings=settings, user=user, params=dict(request.path_params), query=dict(request.query_params), body=body, ip=ip, db=db)
                res = await r.fn(ctx)
            if isinstance(res, Response):  # файл (фото) — отдаём как есть
                res.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - t0) * 1000:.0f}"
                return res
            status, data = res if isinstance(res, tuple) else (200, res)
            resp = JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})
            resp.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - t0) * 1000:.0f}"
            return resp
        except ApiError as e:
            for fn in (ctx.on_error if ctx else []):
                try:
                    await fn()
                except Exception:
                    log.exception("on_error hook failed in %s %s", r.method, r.path)
            return _err(e.status, e.code, e.message, e.fields, e.extra)
        except Conflict:
            return _err(409, "conflict", "Не удалось сохранить: данные конфликтуют. Обновите страницу и повторите.")
        except DbUnavailable as e:
            log.error("db unavailable: %s", e)
            return _err(503, "db_unavailable", "Сервис временно недоступен. Подождите несколько секунд и повторите.")
        except Exception:
            log.exception("unhandled error in %s %s", r.method, r.path)
            return _err(500, "internal", "Что-то пошло не так. Мы уже знаем, попробуйте ещё раз.")
    return endpoint


# Заголовки безопасности для всех ответов (RM-09). Интерфейс не использует встроенные скрипты и сторонние ресурсы,
# поэтому скрипты разрешены только со своего адреса; стили в разметке задаются атрибутом style — для них 'unsafe-inline'.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; "
       "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
SECURITY_HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")


class SecurityHeaders:
    """ASGI-обёртка: добавляет заголовки безопасности. HSTS — только для HTTPS (в том числе за прокси Render)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        hdrs = dict(scope.get("headers") or [])
        https = scope.get("scheme") == "https" or hdrs.get(b"x-forwarded-proto", b"").split(b",")[0].strip() == b"https"

        async def send_with_headers(msg):
            if msg["type"] == "http.response.start":
                have = {k.lower() for k, _ in msg.get("headers", [])}
                extra = [h for h in SECURITY_HEADERS if h[0] not in have]
                if https:
                    extra.append(HSTS)
                msg = {**msg, "headers": list(msg.get("headers", [])) + extra}
            await send(msg)
        await self.app(scope, receive, send_with_headers)


def build_app(db: Database, settings: Settings) -> Starlette:
    limiter = Limiter(settings.rate_limit_scale)
    routes = [SRoute(r.path, _make_endpoint(r, db, settings, limiter), methods=[r.method]) for r in ROUTES]
    static_root = os.path.realpath(settings.static_dir)

    async def api_not_found(request: Request):
        return _err(404, "not_found", "Такого метода нет")

    async def static(request: Request):
        rel = request.path_params.get("path", "") or "index.html"
        full = os.path.realpath(os.path.join(static_root, rel))
        if not full.startswith(static_root + os.sep) or not os.path.isfile(full):
            full = os.path.join(static_root, "index.html")  # SPA: неизвестный путь отдаёт приложение
            if not os.path.isfile(full):
                return Response("frontend не найден", status_code=404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        cache = "no-cache" if full.endswith(".html") else "public, max-age=300"
        return FileResponse(full, media_type=ctype, headers={"Cache-Control": cache})

    routes += [SRoute("/api/{rest:path}", api_not_found, methods=["GET", "POST", "PATCH", "PUT", "DELETE"]),
               SRoute("/", static), SRoute("/{path:path}", static)]

    @contextlib.asynccontextmanager
    async def lifespan(app):
        if settings.demo_mode:
            try:  # прогреваем демо-данные, чтобы первый тестировщик не ждал
                from .seed import ensure_demo
                from datetime import datetime, timedelta, timezone
                today = datetime.now(timezone(timedelta(hours=settings.tz_offset_hours))).date()
                async with db.session(None) as s:
                    await ensure_demo(s, settings, today)
            except Exception:
                log.exception("не удалось подготовить демо-данные при старте")
        yield
        await db.close()

    app = Starlette(routes=routes, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=800)
    app.add_middleware(SecurityHeaders)
    return app
