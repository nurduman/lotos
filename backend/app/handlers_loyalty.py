"""Скидки и бонусы постоянных клиентов (docs/design/LOYALTY_PRICING.md).
Списание и начисление бонусов по заказам — в handlers.py (создание, правка, статус), здесь — настройки, баланс и ручные операции."""
from . import repo
from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, deny_in_demo, route, uuid_ok

DIRECTOR = ("director",)


def _settings(row) -> dict:
    return {"cashback_pct": float(row["cashback_pct"]), "bonus_max_pct": row["bonus_max_pct"], "enabled": float(row["cashback_pct"]) > 0}


@route("GET", "/api/loyalty", roles=MANAGER)
async def loyalty_get(c: Ctx):
    return _settings(await repo.loyalty(c.s, c.tid))


@route("PUT", "/api/settings/loyalty", roles=DIRECTOR)
async def loyalty_put(c: Ctx):
    await deny_in_demo(c, "менять правила бонусов")
    cb, mx, errors = rules.pct_field(c.body.get("cashback_pct"), 30), rules.int_field(c.body.get("bonus_max_pct"), 0, 100), {}
    if cb is None:
        errors["cashback_pct"] = "От 0 до 30 %, например 5 или 2,5"
    if mx is None:
        errors["bonus_max_pct"] = "Целое число от 0 до 100"
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    return _settings(await repo.set_loyalty(c.s, c.tid, str(cb), mx))


@route("GET", "/api/client-lookup", roles=MANAGER)  # не /api/clients/…: там уже /api/clients/{id}
async def client_lookup(c: Ctx):
    """Знакомый ли заказчик (по телефону в форме заказа): скидка, бонусы и сколько заказов."""
    phone = rules.normalize_phone(str(c.query.get("phone") or ""))
    if not phone:
        return {"client": None}
    cl = await repo.client_by_phone(c.s, phone)
    if not cl:
        return {"client": None}
    lo = await repo.loyalty(c.s, c.tid)
    return {"client": {**cl, "bonus": max(0, await repo.bonus_balance(c.s, cl["id"]))}, "loyalty": _settings(lo)}


async def _client(c: Ctx, cid):
    cl = await repo.get_client(c.s, uuid_ok(cid))
    if not cl:
        raise ApiError(404, "not_found", "Клиент не найден")
    return cl


@route("PUT", "/api/clients/{id}/discount", roles=MANAGER)
async def client_discount(c: Ctx):
    cl = await _client(c, c.params["id"])
    d = rules.int_field(c.body.get("discount_pct"), 0, 50)
    if d is None:
        raise ApiError(422, "validation", "Скидка — целое число от 0 до 50 %", {"discount_pct": "От 0 до 50"})
    await repo.set_discount(c.s, cl["id"], d)
    return {"discount_pct": d}


@route("POST", "/api/clients/{id}/bonus", roles=DIRECTOR)
async def client_bonus(c: Ctx):
    """Подарить или списать бонусы вручную (день рождения, компенсация). Только директор, с причиной."""
    cl = await _client(c, c.params["id"])
    d = rules.int_field(c.body.get("delta"), -1_000_000, 1_000_000)
    note = " ".join(str(c.body.get("note") or "").split())[:200]
    errors = {}
    if not d:
        errors["delta"] = "Сколько бонусов: например 1000 или -500"
    if not note:
        errors["note"] = "Укажите причину"
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    bal = await repo.bonus_balance(c.s, cl["id"], lock=True)
    if bal + d < 0:
        raise ApiError(422, "validation", f"У клиента только {max(bal, 0)} бонусов", {"delta": f"Можно списать не больше {max(bal, 0)}"})
    await repo.add_bonus(c.s, c.tid, c.user, cl["id"], d, "manual", note)
    return {"bonus": bal + d, "moves": await repo.bonus_moves(c.s, cl["id"])}
