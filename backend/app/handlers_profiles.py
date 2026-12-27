"""Профили заказчиков и получателей: заметки, важные даты и напоминания, адреса, аналитика.

Всё только для менеджера и директора (флорист контактов не видит). Данные студии изолированы RLS.
Скидки постоянным клиентам здесь не считаются: правила скидок — денежная логика, её задаёт владелец.
"""
from . import repo
from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, order_view, route, uuid_ok

UPCOMING_DAYS = 14
ANNIV_AHEAD = 2  # «год назад заказывал(а)» — за 2 дня (PRD-4)


async def _client(c: Ctx, cid: str) -> dict:
    cl = await repo.get_client(c.s, uuid_ok(cid))
    if not cl:
        raise ApiError(404, "not_found", "Клиент не найден")
    return cl


async def _dates(c: Ctx, cid: str) -> list[dict]:
    rows = await repo.list_dates(c.s, cid)
    soon = {x["id"]: x for x in rules.upcoming_dates(rows, c.today, UPCOMING_DAYS)}
    out = []
    for r in rows:
        nd = rules.next_occurrence(r["month"], r["day"], c.today)
        out.append({**r, "next": nd.isoformat(), "days_left": (nd - c.today).days, "due": r["id"] in soon and soon[r["id"]]["due"]})
    return sorted(out, key=lambda x: x["days_left"])


@route("GET", "/api/clients/{id}/profile", roles=MANAGER)
async def client_profile(c: Ctx):
    cl = await _client(c, c.params["id"])
    return {"client": cl, "stats": await repo.client_stats(c.s, cl["id"]), "favorites": await repo.client_favorites(c.s, cl["id"]),
            "recipients": await repo.list_recipients(c.s, cl["id"]), "dates": await _dates(c, cl["id"]),
            "addresses": await repo.client_addresses(c.s, cl["id"]),
            "orders": [order_view(o, "manager") for o in await repo.client_orders(c.s, cl["id"])],
            "loyalty": {"bonus": await repo.bonus_balance(c.s, cl["id"]), "moves": await repo.bonus_moves(c.s, cl["id"]),
                        "discount_pct": cl["discount_pct"], **{k: (float(v) if k == "cashback_pct" else v) for k, v in (await repo.loyalty(c.s, c.tid)).items()}}}


@route("POST", "/api/clients/{id}/dates", roles=MANAGER)
async def client_date_add(c: Ctx):
    cl = await _client(c, c.params["id"])
    clean, errors = rules.validate_client_date(c.body, c.today.year)
    rid = c.body.get("recipient_id")
    if rid:
        r = await repo.get_recipient(c.s, uuid_ok(str(rid)).lower())
        if not r or r["client_id"] != cl["id"]:
            errors["recipient_id"] = "Получатель не найден"
        else:
            clean["recipient_id"] = r["id"]
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    if len(await repo.list_dates(c.s, cl["id"])) >= 30:
        raise ApiError(409, "too_many", "У клиента уже 30 дат — удалите лишние")
    await repo.add_date(c.s, c.tid, cl["id"], clean)
    return 201, {"dates": await _dates(c, cl["id"])}


@route("DELETE", "/api/clients/{id}/dates/{did}", roles=MANAGER)
async def client_date_delete(c: Ctx):
    cl = await _client(c, c.params["id"])
    if not await repo.delete_date(c.s, cl["id"], uuid_ok(c.params["did"])):
        raise ApiError(404, "not_found", "Дата не найдена")
    return {"dates": await _dates(c, cl["id"])}


@route("GET", "/api/reminders", roles=MANAGER)
async def reminders(c: Ctx):
    """«Скоро праздники»: даты заказчиков в ближайшие две недели, кроме тех, по которым уже связались в этом году."""
    items = rules.upcoming_dates(await repo.all_dates(c.s), c.today, UPCOMING_DAYS)
    anniv = [{"id": a["id"], "number": a["number"], "client_id": a["client_id"], "client_name": a["client_now"] or a["client_name"],
              "client_phone": a["client_phone"], "recipient_name": a["recipient_name"], "items": a["items"],
              "lines": [x.get("name") for x in a["lines"] or []][:6], "was": a["due_date"], "next": a["ad"], "days_left": a["days_left"]}
             for a in await repo.anniversaries(c.s, c.today, ANNIV_AHEAD)]
    anniv.sort(key=lambda a: (a["days_left"], a["client_name"]))
    return {"items": items[:50], "days": UPCOMING_DAYS, "anniv": anniv, "anniv_days": ANNIV_AHEAD}


@route("POST", "/api/reminders/anniv/{oid}/hide", roles=MANAGER)
async def anniversary_hide(c: Ctx):
    """«Скрыть» напоминание «год назад заказывал(а)» — больше по этому заказу не напомним."""
    o = await repo.get_order(c.s, uuid_ok(c.params["oid"]))
    if not o or o["status"] != "done":
        raise ApiError(404, "not_found", "Заказ не найден")
    await repo.hide_anniversary(c.s, c.tid, o["id"], c.user)
    return {"ok": True}


@route("POST", "/api/reminders/{did}/done", roles=MANAGER)
async def reminder_done(c: Ctx):
    did = uuid_ok(c.params["did"]).lower()
    row = next((r for r in await repo.all_dates(c.s) if r["id"] == did), None)
    if not row:
        raise ApiError(404, "not_found", "Дата не найдена")
    await repo.set_date_done(c.s, did, rules.next_occurrence(row["month"], row["day"], c.today).year)
    return {"ok": True}


@route("GET", "/api/recipients/{id}", roles=MANAGER)
async def recipient_get(c: Ctx):
    r = await repo.get_recipient(c.s, uuid_ok(c.params["id"]))
    if not r:
        raise ApiError(404, "not_found", "Получатель не найден")
    dates = [d for d in await _dates(c, r["client_id"]) if d["recipient_id"] == r["id"]]
    return {"recipient": r, "dates": dates, "orders": [order_view(o, "manager") for o in await repo.recipient_orders(c.s, r["id"])]}


@route("PATCH", "/api/recipients/{id}", roles=MANAGER)
async def recipient_patch(c: Ctx):
    r = await repo.get_recipient(c.s, uuid_ok(c.params["id"]))
    if not r:
        raise ApiError(404, "not_found", "Получатель не найден")
    name = " ".join(str(c.body.get("name", r["name"]) or "").split())
    note = str(c.body.get("note", r["note"]) or "").strip()
    errors = {}
    if len(name) > 120:
        errors["name"] = "Слишком длинно (максимум 120 символов)"
    if not name and not r["phone"]:
        errors["name"] = "Укажите имя получателя"
    if len(note) > 500:
        errors["note"] = "Слишком длинно (максимум 500 символов)"
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    return {"recipient": await repo.update_recipient(c.s, r["id"], name, note)}
