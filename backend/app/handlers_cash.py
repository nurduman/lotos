"""Касса: поступления денег по заказам за день, отметка «чек выбит» и сверка с отчётом кассы студии (sql/015_cash.sql).
Лотос не печатает чеки сам: чек выбивает касса студии (Kaspi, Webkassa, Umag…), а здесь видно, по каким оплатам чека ещё нет
и сходится ли день по способам оплаты. Финансовые формулы не затрагиваются."""
from datetime import date, datetime, timedelta, timezone

from .domain import rules
from .errors import ApiError
from .handlers import MANAGER, Ctx, route

MAX_SUM = 100_000_000


def _day(c: Ctx) -> date:
    v = c.query.get("day") or c.today.isoformat()
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise ApiError(422, "validation", "Неверная дата", {"day": "Дата в формате ГГГГ-ММ-ДД"})
    if not date(2020, 1, 1) <= d <= c.today + timedelta(days=1):
        raise ApiError(422, "validation", "Дата вне допустимого диапазона", {"day": "Не раньше 2020 года и не в будущем"})
    return d


def _bounds(c: Ctx, d: date) -> tuple[str, str]:
    tz = timezone(timedelta(hours=c.settings.tz_offset_hours))
    a = datetime(d.year, d.month, d.day, tzinfo=tz)
    return a.isoformat(), (a + timedelta(days=1)).isoformat()


async def _summary(c: Ctx, d: date) -> dict:
    a, b = _bounds(c, d)
    items = await c.s.fetch(
        "SELECT p.id, p.order_id, o.number, o.name AS customer_name, p.amount, p.method, p.at, p.actor_name, p.receipt, p.legacy "
        "FROM payments p JOIN orders o ON o.tenant_id = p.tenant_id AND o.id = p.order_id "
        "WHERE p.at >= CAST(:a AS text)::timestamptz AND p.at < CAST(:b AS text)::timestamptz ORDER BY p.at",
        {"a": a, "b": b})
    totals: dict[str, int] = {}
    for p in items:
        m = p["method"] or "Не указан"
        totals[m] = totals.get(m, 0) + int(p["amount"])
    closing = await c.s.one(
        "SELECT day, sums, note, actor_name, at FROM cash_closings WHERE day = CAST(:d AS text)::date", {"d": d.isoformat()})
    no_receipt = [p for p in items if not p["receipt"] and not p["legacy"] and int(p["amount"]) > 0]
    diff = {}
    if closing:
        for m in sorted(closing["sums"]):  # сверяем только способы, внесённые из отчёта кассы
            diff[m] = int(closing["sums"].get(m, 0)) - totals.get(m, 0)
    return {"day": d.isoformat(), "items": items, "totals": totals, "total": sum(totals.values()),
            "methods": rules.PAY_METHODS, "no_receipt": len(no_receipt),
            "no_receipt_sum": sum(int(p["amount"]) for p in no_receipt), "closing": closing, "diff": diff}


@route("GET", "/api/cash", roles=MANAGER)
async def cash_day(c: Ctx):
    return await _summary(c, _day(c))


@route("PATCH", "/api/payments/{id}", roles=MANAGER)
async def payment_receipt(c: Ctx):
    v = c.body.get("receipt")
    if not isinstance(v, str) or len(v.strip()) > 40:
        raise ApiError(422, "validation", "Проверьте отметку о чеке", {"receipt": "Номер чека до 40 символов, «выбит» или пусто"})
    v = v.strip()
    row = await c.s.one(
        "UPDATE payments SET receipt = :r, receipt_at = CASE WHEN :r = '' THEN NULL ELSE now() END "
        "WHERE id = CAST(:id AS uuid) AND amount > 0 RETURNING id, receipt",
        {"r": v, "id": c.params["id"]})
    if not row:
        raise ApiError(404, "not_found", "Поступление не найдено")
    return row


@route("PUT", "/api/cash/closing", roles=MANAGER)
async def cash_closing(c: Ctx):
    try:
        d = date.fromisoformat(str(c.body.get("day") or ""))
    except ValueError:
        raise ApiError(422, "validation", "Неверная дата", {"day": "Дата в формате ГГГГ-ММ-ДД"})
    if d > c.today:
        raise ApiError(422, "validation", "Нельзя сверить будущий день", {"day": "Выберите сегодня или прошлый день"})
    raw = c.body.get("sums")
    if not isinstance(raw, dict) or len(raw) > 10:
        raise ApiError(422, "validation", "Укажите суммы из отчёта кассы", {"sums": "Суммы по способам оплаты"})
    sums, errors = {}, {}
    for k, v in raw.items():
        if k not in rules.PAY_METHODS:
            errors[k] = "Неизвестный способ оплаты"
            continue
        if v in (None, ""):
            continue
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_SUM:
            errors[k] = "Сумма — целое число в тенге, не меньше нуля"
            continue
        sums[k] = v
    note = c.body.get("note") or ""
    if not isinstance(note, str) or len(note) > 300:
        errors["note"] = "Комментарий до 300 символов"
    if errors:
        raise ApiError(422, "validation", "Проверьте суммы", errors)
    await c.s.run(
        "INSERT INTO cash_closings (tenant_id, day, sums, note, actor_id, actor_name) "
        "VALUES (app_tenant(), CAST(:d AS text)::date, CAST(:s AS text)::jsonb, :n, CAST(:u AS uuid), :un) "
        "ON CONFLICT (tenant_id, day) DO UPDATE SET sums = EXCLUDED.sums, note = EXCLUDED.note, "
        "actor_id = EXCLUDED.actor_id, actor_name = EXCLUDED.actor_name, at = now()",
        {"d": d.isoformat(), "s": sums, "n": note.strip(), "u": c.user["id"], "un": c.user["name"]})
    return await _summary(c, d)
