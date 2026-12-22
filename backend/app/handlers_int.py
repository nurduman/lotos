"""Площадки: Kaspi Магазин. Токен — только у директора и только на запись; заказы загружает менеджер или директор.

Надёжность: каждая проверка ограничена по времени (integrations.TIMEOUT на запрос), повторная проверка не чаще раза
в минуту на студию, один заказ площадки создаётся один раз (уникальный ext_id). Ошибка площадки не ломает работу
студии: она сохраняется и видна директору, а заказы можно внести вручную.
"""
import asyncio

from . import integrations as kaspi
from . import repo
from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, deny_in_demo, order_view, route

DIRECTOR = ("director",)
MIN_INTERVAL = 60  # секунд между проверками одной студии


def _view(row) -> dict:
    if not row:
        return {"connected": False}
    return {"connected": True, "enabled": row["enabled"], "token_tail": row["token_tail"], "last_sync": row["last_sync"],
            "last_ok": row["last_ok"], "last_error": row["last_error"], "imported": row["imported"]}


@route("GET", "/api/integrations/kaspi", roles=MANAGER)
async def kaspi_get(c: Ctx):
    return _view(await repo.get_integration(c.s, "kaspi"))


@route("PUT", "/api/integrations/kaspi", roles=DIRECTOR)
async def kaspi_put(c: Ctx):
    await deny_in_demo(c, "подключать площадки")
    if "token" in c.body:
        token = kaspi.clean_token(c.body.get("token"))
        if not token:
            raise ApiError(422, "validation", "Проверьте токен", {"token": "Скопируйте токен из кабинета Kaspi целиком: Настройки → Токен API"})
        await repo.save_integration(c.s, c.tid, "kaspi", kaspi.seal(c.settings.jwt_secret, token), token[-4:])
    elif "enabled" in c.body:
        if not await repo.get_integration(c.s, "kaspi"):
            raise ApiError(404, "not_found", "Kaspi ещё не подключён")
        await repo.set_integration(c.s, "kaspi", enabled=bool(c.body["enabled"]))
    else:
        raise ApiError(422, "validation", "Нечего сохранять")
    return _view(await repo.get_integration(c.s, "kaspi"))


@route("DELETE", "/api/integrations/kaspi", roles=DIRECTOR)
async def kaspi_delete(c: Ctx):
    await deny_in_demo(c, "отключать площадки")
    await repo.delete_integration(c.s, "kaspi")
    return {"connected": False}


@route("POST", "/api/integrations/kaspi/sync", roles=MANAGER)
async def kaspi_sync(c: Ctx):
    """Забирает новые заказы Kaspi. Экран доски вызывает это раз в несколько минут; кнопка — сразу."""
    row = await repo.get_integration(c.s, "kaspi")
    if not row or not row["enabled"]:
        return {"connected": bool(row), "created": [], "skipped": 0}
    claimed = await repo.claim_sync(c.s, "kaspi", MIN_INTERVAL)
    if not claimed:
        return {"connected": True, "created": [], "skipped": 0, "recent": True, "state": _view(row)}
    try:
        token = kaspi.unseal(c.settings.jwt_secret, claimed["token_enc"])
    except Exception:
        await repo.set_integration(c.s, "kaspi", last_error="Токен не читается — введите его заново")
        return {"connected": True, "created": [], "skipped": 0, "error": "Токен не читается — введите его заново"}
    try:
        raw = await asyncio.to_thread(kaspi.fetch_kaspi, token, c.now)
    except kaspi.SourceError as e:
        await repo.set_integration(c.s, "kaspi", last_error=str(e))
        return {"connected": True, "created": [], "skipped": 0, "error": str(e)}
    created, skipped, problems = [], 0, []
    for o in raw:
        f = kaspi.map_kaspi(o, c.settings.tz_offset_hours, c.today)
        if not f:
            skipped += 1
            continue
        if await repo.order_by_ext(c.s, "kaspi", f["ext_id"]):
            skipped += 1
            continue
        clean, errors = rules.validate_order(f, c.today, channels=rules.CHANNELS)
        errors.update(rules.settle_payment(clean) if not errors.keys() & {"price", "paid"} else {})
        if errors:
            problems.append(f"№{f['ext_id']}: {', '.join(sorted(errors.values()))}")
            continue
        clean.update(ext_source="kaspi", ext_id=f["ext_id"])
        client_id = await repo.upsert_client(c.s, c.tid, clean["name"], clean["phone"])
        # параллельные проверки одной студии упорядочены блокировкой строки integrations в claim_sync
        oid = await repo.insert_order(c.s, c.tid, c.user, clean, client_id)
        await repo.add_event(c.s, c.tid, oid, c.user, "created", f"Заказ из Kaspi (№{f['ext_id']})", rev=1)
        created.append(order_view(await repo.get_order(c.s, oid), "manager"))
    msg = ("Не все заказы загрузились: " + "; ".join(problems))[:300] if problems else ""
    await repo.set_integration(c.s, "kaspi", last_ok=True, last_error=msg, imported_add=len(created))
    return {"connected": True, "created": [{"id": o["id"], "number": o["number"], "name": o["name"]} for o in created],
            "skipped": skipped, "error": msg}
