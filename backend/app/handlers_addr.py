"""Адрес доставки: подсказки (история студии + 2GIS) и город студии по умолчанию.

Надёжность: подсказка никогда не ломает форму. 2GIS отвечает за TIMEOUT секунд или не участвует; при ошибке
менеджер видит адреса из прошлых заказов студии и вводит остальное вручную. Запросов к 2GIS — не больше
RATE в минуту на студию (DEMO_RATE — в общей демо-студии) и не больше DGIS_DAILY_BUDGET в сутки на весь ключ:
ключ платный, и без общего потолка его можно израсходовать, регистрируя новые студии (RESILIENCE_AUDIT R3).
Счётчики в памяти процесса; после перезапуска сутки считаются заново — потолок всё равно ограничивает расход.
"""
import asyncio
import os
import time
from collections import defaultdict, deque

from . import geo, repo
from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, deny_in_demo, route

DIRECTOR = ("director",)
RATE = 120
DEMO_RATE = 20
DEMO_DAILY = 300
_calls: dict[str, deque] = defaultdict(deque)
_day = {"day": "", "all": 0, "demo": 0}


def daily_budget() -> int:
    return int(os.environ.get("DGIS_DAILY_BUDGET", "3000"))


def _allow(tid: str, demo: bool = False) -> str:
    """'' — можно; 'minute' — лимит студии в минуту; 'day' — исчерпан дневной потолок ключа (или демо)."""
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 5 * 3600))  # сутки по Алматы
    if _day["day"] != today:
        _day.update(day=today, all=0, demo=0)
    if _day["all"] >= daily_budget() or (demo and _day["demo"] >= DEMO_DAILY):
        return "day"
    now, q = time.monotonic(), _calls[tid]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= (DEMO_RATE if demo else RATE):
        return "minute"
    q.append(now)
    _day["all"] += 1
    if demo:
        _day["demo"] += 1
    if len(_calls) > 5000:
        _calls.clear()
    return ""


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
    limit = _allow(c.tid, bool(t and t.get("is_demo")))
    if limit == "minute":
        return {"items": history, "provider": "busy", "warning": "Слишком много запросов подсказок — подождите минуту"}
    if limit == "day":
        return {"items": history, "provider": "busy", "warning": "Подсказки 2GIS на сегодня закончились — введите адрес вручную"}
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
