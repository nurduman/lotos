"""Адрес доставки: подсказки (история студии + 2GIS) и город студии по умолчанию.

Надёжность: подсказка никогда не ломает форму. 2GIS отвечает за TIMEOUT секунд или не участвует; при ошибке
менеджер видит адреса из прошлых заказов студии и вводит остальное вручную. Запросов к 2GIS — не больше
RATE в минуту на студию (ключ платный, лимит общий).
"""
import asyncio
import time
from collections import defaultdict, deque

from . import geo, repo
from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, deny_in_demo, route

DIRECTOR = ("director",)
RATE = 120
_calls: dict[str, deque] = defaultdict(deque)


def _allow(tid: str) -> bool:
    now, q = time.monotonic(), _calls[tid]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= RATE:
        return False
    q.append(now)
    if len(_calls) > 5000:
        _calls.clear()
    return True


@route("GET", "/api/address/suggest", roles=MANAGER)
async def address_suggest(c: Ctx):
    q = " ".join(str(c.query.get("q") or "").split())[:100]
    t = await repo.tenant_info(c.s, c.tid)
    city = c.query.get("city") or (t and t.get("city")) or "Алматы"
    if city not in rules.CITIES and len(city) > 40:
        raise ApiError(422, "validation", "Неизвестный город")
    if len(q) < 3:
        return {"items": [], "provider": "none"}
    history = [{**h["parts"], "label": h["addr"], "source": "history"} for h in await repo.address_history(c.s, q, city)]
    if not geo.key():
        return {"items": history, "provider": "off"}
    if city not in rules.CITIES:
        return {"items": history, "provider": "city", "warning": "Подсказки 2GIS — только по Алматы и Астане"}
    if not _allow(c.tid):
        return {"items": history, "provider": "busy", "warning": "Слишком много запросов подсказок — подождите минуту"}
    try:
        found = await asyncio.to_thread(geo.suggest, q, city)
    except geo.GeoError as e:
        return {"items": history, "provider": "error", "warning": f"{e}. Введите адрес вручную"}
    known = {h["label"].lower() for h in history}
    return {"items": history + [x for x in found if x["label"].lower() not in known][: max(0, 8 - len(history))], "provider": "2gis"}


@route("PUT", "/api/settings/city", roles=DIRECTOR)
async def city_put(c: Ctx):
    await deny_in_demo(c, "менять город студии")
    city = " ".join(str(c.body.get("city") or "").split())
    if not 1 <= len(city) <= 40:
        raise ApiError(422, "validation", "Укажите город", {"city": "Укажите город"})
    await repo.set_city(c.s, c.tid, city)
    return {"city": city}
