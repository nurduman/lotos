"""Несколько точек студии (sql/017_branches.sql).
Пока точка одна, студия работает как раньше. Директор добавляет вторую точку — появляются обе, прежние заказы и склад
относятся к первой. У каждой точки свои заказы и свой склад; сотрудника можно привязать к точке — тогда сервер показывает
ему только её заказы и склад, что бы ни выбрал интерфейс. Директор видит сводку по точкам за месяц."""
from datetime import date

from .errors import ApiError, Conflict
from .handlers import ANY, DIRECTOR, Ctx, _load, branch_allows, deny_in_demo, route, uuid_ok
from .domain import rules

MAX_BRANCHES = 20


async def list_branches(c: Ctx) -> list:
    return await c.s.fetch("SELECT id, name, addr FROM branches ORDER BY created_at, id")


async def check_branch(c: Ctx, bid) -> str | None:
    """Проверяет точку из запроса: своя студия (RLS), доступна сотруднику. Пусто — основная (подставит база)."""
    fixed = c.user.get("branch_id")
    if not bid:
        return fixed
    bid = str(bid)
    if not await c.s.one("SELECT id FROM branches WHERE id = CAST(:b AS uuid)", {"b": uuid_ok(bid)}) or not branch_allows(c, bid):
        raise ApiError(422, "validation", "Такой точки нет", {"branch_id": "Выберите точку из списка"})
    return bid


async def main_branch(c: Ctx) -> str | None:
    r = await c.s.one("SELECT id FROM branches ORDER BY created_at, id LIMIT 1")
    return r["id"] if r else None


def _clean(c: Ctx) -> tuple[str, str]:
    name = " ".join(str(c.body.get("name") or "").split())[:60]
    addr = " ".join(str(c.body.get("addr") or "").split())[:200]
    if not name:
        raise ApiError(422, "validation", "Назовите точку", {"name": "Например: «ТРЦ Mega» или «Абая, 10»"})
    return name, addr


@route("GET", "/api/branches", roles=ANY)
async def branches_get(c: Ctx):
    return {"branches": await list_branches(c), "mine": c.user.get("branch_id")}


@route("POST", "/api/branches", roles=DIRECTOR)
async def branches_add(c: Ctx):
    await deny_in_demo(c, "добавлять точки")
    name, addr = _clean(c)
    have = await list_branches(c)
    if len(have) >= MAX_BRANCHES:
        raise ApiError(422, "validation", f"Не больше {MAX_BRANCHES} точек")
    try:
        if not have:  # первая добавленная точка — значит, их становится две: заводим основную и переносим в неё всё прежнее
            main = " ".join(str(c.body.get("main_name") or "").split())[:60] or "Основная точка"
            if main.lower() == name.lower():
                raise ApiError(422, "validation", "У точек должны быть разные названия", {"name": "Название уже занято"})
            m = await c.s.one("INSERT INTO branches (tenant_id, name) VALUES (app_tenant(), :n) RETURNING id", {"n": main})
            await c.s.run("UPDATE orders SET branch_id = CAST(:b AS uuid) WHERE branch_id IS NULL", {"b": m["id"]})
            await c.s.run("UPDATE stock_items SET branch_id = CAST(:b AS uuid) WHERE branch_id IS NULL", {"b": m["id"]})
        await c.s.one("INSERT INTO branches (tenant_id, name, addr) VALUES (app_tenant(), :n, :a) RETURNING id", {"n": name, "a": addr})
    except Conflict:
        raise ApiError(409, "exists", "Точка с таким названием уже есть", {"name": "Название уже занято"})
    return 201, {"branches": await list_branches(c)}


@route("PATCH", "/api/branches/{id}", roles=DIRECTOR)
async def branches_edit(c: Ctx):
    await deny_in_demo(c, "менять точки")
    name, addr = _clean(c)
    try:
        row = await c.s.one("UPDATE branches SET name = :n, addr = :a WHERE id = CAST(:b AS uuid) RETURNING id",
                            {"n": name, "a": addr, "b": uuid_ok(c.params["id"])})
    except Conflict:
        raise ApiError(409, "exists", "Точка с таким названием уже есть", {"name": "Название уже занято"})
    if not row:
        raise ApiError(404, "not_found", "Точка не найдена")
    return {"branches": await list_branches(c)}


@route("POST", "/api/team/{id}/branch", roles=DIRECTOR)
async def team_branch(c: Ctx):
    """Привязать сотрудника к точке (или «все точки» — branch_id: null). Директора не привязываем: он видит всё."""
    await deny_in_demo(c, "менять точки сотрудников")
    uid = uuid_ok(c.params["id"])
    u = await c.s.one("SELECT id, role FROM users WHERE id = CAST(:u AS uuid)", {"u": uid})
    if not u:
        raise ApiError(404, "not_found", "Сотрудник не найден")
    bid = c.body.get("branch_id") or None
    if bid and u["role"] == "director":
        raise ApiError(422, "validation", "Директор видит все точки", {"branch_id": "Директора не привязывают к точке"})
    if bid and not await c.s.one("SELECT id FROM branches WHERE id = CAST(:b AS uuid)", {"b": uuid_ok(str(bid))}):
        raise ApiError(422, "validation", "Такой точки нет", {"branch_id": "Выберите точку из списка"})
    await c.s.run("UPDATE users SET branch_id = CAST(:b AS text)::uuid WHERE id = CAST(:u AS uuid)", {"b": bid, "u": uid})
    return {"user": {"id": uid, "branch_id": bid}}


@route("POST", "/api/orders/{id}/branch", roles=("manager", "director"))
async def order_branch(c: Ctx):
    """Перенести заказ в другую точку (например, собирать будут там, где есть нужные цветы). Только пока его не начали собирать."""
    o = await _load(c, c.params["id"], lock=True)
    bid = await check_branch(c, c.body.get("branch_id"))
    if not bid:
        raise ApiError(422, "validation", "Выберите точку", {"branch_id": "Выберите точку из списка"})
    if o["status"] != "new" or o["stock_done"] or o["sent_rev"] > 0:
        raise ApiError(409, "conflict", "Заказ уже передан флористу — перенести в другую точку нельзя")
    if o["lines"]:
        other = await c.s.one("SELECT count(*) AS n FROM stock_items WHERE id = ANY(CAST(:ids AS text)::uuid[]) AND branch_id IS DISTINCT FROM CAST(:b AS uuid)",
                              {"ids": "{" + ",".join(x["item_id"] for x in o["lines"]) + "}", "b": bid})
        if other["n"]:
            raise ApiError(409, "conflict", "В составе цветы со склада другой точки — сначала поменяйте состав")
    await c.s.run("UPDATE orders SET branch_id = CAST(:b AS uuid) WHERE id = CAST(:o AS uuid)", {"b": bid, "o": o["id"]})
    return {"ok": True, "branch_id": bid}


@route("GET", "/api/branches/summary", roles=DIRECTOR)
async def branches_summary(c: Ctx):
    """Сводка директора по точкам за месяц: заказы, сумма заказов, получено денег, средний чек, низкие остатки.
    Это та же выручка, что в заказах (цена заказа), разложенная по точкам; финансовые формулы не меняются."""
    m = c.query.get("month") or c.today.strftime("%Y-%m")
    first = rules.parse_date(m + "-01") if len(m) == 7 else None
    if not first:
        raise ApiError(422, "validation", "Неверный месяц", {"month": "Формат ГГГГ-ММ"})
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    rows = await c.s.fetch(
        "SELECT b.id, b.name, b.addr, "
        " (SELECT count(*) FROM orders o WHERE o.branch_id = b.id AND o.status <> 'cancelled' AND o.due_date >= CAST(:f AS text)::date AND o.due_date < CAST(:n AS text)::date)::int AS orders, "
        " (SELECT count(*) FROM orders o WHERE o.branch_id = b.id AND o.status = 'done' AND o.due_date >= CAST(:f AS text)::date AND o.due_date < CAST(:n AS text)::date)::int AS done, "
        " (SELECT coalesce(sum(o.price), 0) FROM orders o WHERE o.branch_id = b.id AND o.status <> 'cancelled' AND o.due_date >= CAST(:f AS text)::date AND o.due_date < CAST(:n AS text)::date)::bigint AS amount, "
        " (SELECT coalesce(sum(p.amount), 0) FROM payments p JOIN orders o ON o.tenant_id = p.tenant_id AND o.id = p.order_id "
        "   WHERE o.branch_id = b.id AND p.at >= CAST(:fa AS text)::timestamptz AND p.at < CAST(:na AS text)::timestamptz)::bigint AS received, "
        " (SELECT count(*) FROM stock_items i WHERE i.branch_id = b.id AND i.qty <= i.min_qty AND i.min_qty > 0)::int AS low_stock, "
        " (SELECT count(*) FROM users u WHERE u.branch_id = b.id AND u.active)::int AS staff "
        "FROM branches b ORDER BY b.created_at, b.id",
        {"f": first.isoformat(), "n": nxt.isoformat(), "fa": f"{first}T00:00:00+05:00", "na": f"{nxt}T00:00:00+05:00"})
    for r in rows:
        r["avg"] = r["amount"] // r["orders"] if r["orders"] else 0
    total = {k: sum(r[k] for r in rows) for k in ("orders", "done", "amount", "received")}
    total["avg"] = total["amount"] // total["orders"] if total["orders"] else 0
    return {"month": m, "branches": rows, "total": total}
