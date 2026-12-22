"""Уведомления для менеджера и директора и «Что нового» (docs: README → Уведомления)."""
from datetime import datetime

from . import repo_notify
from .domain.releases import LATEST, RELEASES
from .errors import ApiError
from .handlers import MANAGER, Ctx, route

CATS = ("all", "orders", "florist", "stock")


@route("GET", "/api/notifications", roles=MANAGER)
async def notifications(c: Ctx):
    cat = c.query.get("cat") or "all"
    if cat not in CATS:
        raise ApiError(422, "validation", "Неизвестный фильтр", {"cat": "Один из: " + ", ".join(CATS)})
    items = await repo_notify.feed(c.s, c.user["id"], cat)
    return {"items": items, "unread": await repo_notify.unread(c.s, c.user["id"]),
            "whatsnew": await repo_notify.whatsnew_seen(c.s, c.user["id"]) != LATEST}


@route("GET", "/api/notifications/count", roles=MANAGER)
async def notifications_count(c: Ctx):
    return {"unread": await repo_notify.unread(c.s, c.user["id"]),
            "whatsnew": await repo_notify.whatsnew_seen(c.s, c.user["id"]) != LATEST}


@route("POST", "/api/notifications/seen", roles=MANAGER)
async def notifications_seen(c: Ctx):
    at = str(c.body.get("at") or "")[:40]
    try:
        datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(422, "validation", "Неверное время", {"at": "Время последнего показанного уведомления"})
    await repo_notify.mark_seen(c.s, c.user["id"], at)
    return {"unread": await repo_notify.unread(c.s, c.user["id"])}


@route("GET", "/api/whatsnew", roles=MANAGER)
async def whatsnew(c: Ctx):
    return {"releases": RELEASES, "latest": LATEST, "seen": await repo_notify.whatsnew_seen(c.s, c.user["id"])}


@route("POST", "/api/whatsnew/seen", roles=MANAGER)
async def whatsnew_seen(c: Ctx):
    await repo_notify.set_whatsnew_seen(c.s, c.user["id"], LATEST)
    return {"whatsnew": False}
