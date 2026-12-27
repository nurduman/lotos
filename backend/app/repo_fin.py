"""SQL финансового модуля. Session уже привязана к студии (RLS)."""

ENTRY_COLS = "e.id, e.kind, e.category, e.amount::bigint AS amount, e.day, e.account, e.note, e.source, e.ref_id, e.ref_month, e.actor_name, e.created_at"


# ---------- настройки ----------
async def get_settings(s) -> dict:
    row = await s.one("SELECT data FROM fin_settings")
    return row["data"] if row else {}


async def save_settings(s, tid, data: dict):
    await s.run("INSERT INTO fin_settings (tenant_id, data) VALUES (CAST(:t AS uuid), CAST(:d AS text)::jsonb) "
                "ON CONFLICT (tenant_id) DO UPDATE SET data = fin_settings.data || EXCLUDED.data, updated_at = now()", {"t": tid, "d": data})


# ---------- выручка по заказам ----------
async def revenue(s, a, b) -> dict:
    return await s.one(
        "SELECT count(*)::int AS orders, coalesce(sum(price), 0)::bigint AS revenue, "
        "coalesce(sum(price - least(paid, price)) FILTER (WHERE pay <> 'Оплачено'), 0)::bigint AS unpaid "
        "FROM orders WHERE status = 'done' AND due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date", {"a": a, "b": b})


async def revenue_by_day(s, a, b):
    return await s.fetch(
        "SELECT due_date AS day, count(*)::int AS orders, sum(price)::bigint AS revenue FROM orders "
        "WHERE status = 'done' AND due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date GROUP BY due_date ORDER BY due_date", {"a": a, "b": b})


async def revenue_by_month(s, a, b):
    return await s.fetch(
        "SELECT to_char(due_date, 'YYYY-MM') AS month, count(*)::int AS orders, sum(price)::bigint AS revenue FROM orders "
        "WHERE status = 'done' AND due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date GROUP BY 1 ORDER BY 1", {"a": a, "b": b})


async def revenue_by_channel(s, a, b):
    return await s.fetch(
        "SELECT channel, count(*)::int AS orders, sum(price)::bigint AS revenue FROM orders "
        "WHERE status = 'done' AND due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date GROUP BY channel ORDER BY revenue DESC", {"a": a, "b": b})


async def pipeline(s, a, b) -> dict:
    return await s.one(
        "SELECT count(*)::int AS orders, coalesce(sum(price), 0)::bigint AS amount FROM orders "
        "WHERE status IN ('new','assembling','ready','delivery') AND due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date", {"a": a, "b": b})


async def unpaid_orders(s, limit=30):
    return await s.fetch(
        "SELECT id, number, name, phone, due_date, price, paid, price - least(paid, price) AS due, pay, status FROM orders "
        "WHERE status IN ('done','delivery','ready') AND pay <> 'Оплачено' AND price > 0 ORDER BY due_date, number LIMIT CAST(:l AS text)::int", {"l": limit})


async def own_revenue(s, user_id, a, b) -> int:
    """Выручка по выполненным заказам, которые сотрудник оформил или собрал."""
    row = await s.one(
        "SELECT coalesce(sum(o.price), 0)::bigint AS r FROM orders o WHERE o.status = 'done' "
        "AND o.due_date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date AND (o.created_by = CAST(:u AS uuid) OR EXISTS ("
        "SELECT 1 FROM order_events e WHERE e.tenant_id = o.tenant_id AND e.order_id = o.id AND e.kind = 'complete' AND e.actor_id = CAST(:u AS uuid)))",
        {"a": a, "b": b, "u": user_id})
    return row["r"]


# ---------- операции ----------
async def list_entries(s, a, b, kind=None, category=None, limit=1000):
    return await s.fetch(
        f"SELECT {ENTRY_COLS} FROM fin_entries e WHERE e.day BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date "
        "AND (CAST(:k AS text) IS NULL OR e.kind = CAST(:k AS text)) AND (CAST(:c AS text) IS NULL OR e.category = CAST(:c AS text)) "
        "ORDER BY e.day DESC, e.created_at DESC LIMIT CAST(:l AS text)::int", {"a": a, "b": b, "k": kind, "c": category, "l": limit})


async def entries_by_month(s, a, b):
    return await s.fetch(
        "SELECT to_char(day, 'YYYY-MM') AS month, kind, category, sum(amount)::bigint AS amount FROM fin_entries "
        "WHERE day BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date GROUP BY 1, 2, 3", {"a": a, "b": b})


ADDED_COLS = "id, kind, category, amount::bigint AS amount, day, account, note, source, ref_id, ref_month, actor_name, created_at"


async def add_entry(s, tid, user, *, kind, category, amount, day, account, note="", source="manual", ref_id=None, ref_month=None, idem=None):
    """idem — ключ повтора: та же операция, отправленная повторно, не записывается второй раз (возвращается первая)."""
    row = await s.one(
        "INSERT INTO fin_entries (tenant_id, kind, category, amount, day, account, note, source, ref_id, ref_month, actor_id, actor_name, idem) "
        "VALUES (CAST(:t AS uuid), :k, :c, CAST(:a AS text)::bigint, CAST(:d AS text)::date, :acc, :n, :src, CAST(:r AS uuid), CAST(:rm AS text)::date, CAST(:u AS uuid), :un, CAST(:idem AS text)) "
        f"ON CONFLICT (tenant_id, idem) WHERE idem IS NOT NULL DO NOTHING RETURNING {ADDED_COLS}",
        {"t": tid, "k": kind, "c": category, "a": amount, "d": day, "acc": account, "n": note, "src": source, "r": ref_id, "rm": ref_month,
         "u": user["id"] if user else None, "un": user["name"] if user else "Система", "idem": idem})
    if row is None and idem:
        row = await s.one(f"SELECT {ADDED_COLS}, true AS repeat FROM fin_entries WHERE idem = CAST(:idem AS text)", {"idem": idem})
    return row


async def get_entry(s, eid):
    return await s.one(f"SELECT {ENTRY_COLS} FROM fin_entries e WHERE e.id = CAST(:i AS uuid)", {"i": eid})


async def delete_stock_expense(s, doc_id) -> int:
    """Расход «Закуп» отменённой накладной. Возвращает удалённую сумму."""
    row = await s.one("DELETE FROM fin_entries WHERE source = 'stock' AND ref_id = CAST(:d AS uuid) RETURNING amount", {"d": doc_id})
    return row["amount"] if row else 0


async def delete_entry(s, eid):
    await s.run("DELETE FROM fin_entries WHERE id = CAST(:i AS uuid)", {"i": eid})


async def tax_paid(s, start, category="Налог с дохода") -> int:
    row = await s.one("SELECT coalesce(sum(amount), 0)::bigint AS p FROM fin_entries WHERE category = CAST(:c AS text) AND ref_month = CAST(:a AS text)::date",
                      {"a": start, "c": category})
    return row["p"]


# ---------- постоянные платежи ----------
async def list_recurring(s, month):
    return await s.fetch(
        "SELECT r.id, r.name, r.category, r.amount::bigint AS amount, r.pay_day, r.account, r.active, "
        "(SELECT e.id FROM fin_entries e WHERE e.tenant_id = r.tenant_id AND e.source = 'recurring' AND e.ref_id = r.id AND e.ref_month = CAST(:m AS text)::date LIMIT 1) AS posted_id "
        "FROM fin_recurring r ORDER BY r.active DESC, r.pay_day, r.name", {"m": month})


async def get_recurring(s, rid):
    return await s.one("SELECT id, name, category, amount::bigint AS amount, pay_day, account, active FROM fin_recurring WHERE id = CAST(:i AS uuid)", {"i": rid})


async def add_recurring(s, tid, f):
    return await s.one(
        "INSERT INTO fin_recurring (tenant_id, name, category, amount, pay_day, account) VALUES (CAST(:t AS uuid), :n, :c, CAST(:a AS text)::bigint, CAST(:d AS text)::int, :acc) "
        "RETURNING id", {"t": tid, "n": f["name"], "c": f["category"], "a": f["amount"], "d": f["pay_day"], "acc": f["account"]})


async def update_recurring(s, rid, f):
    sets, p = [], {"i": rid}
    for k, typ in (("name", "text"), ("category", "text"), ("amount", "bigint"), ("pay_day", "int"), ("account", "text"), ("active", "boolean")):
        if k in f:
            sets.append(f"{k} = CAST(:{k} AS text)" + (f"::{typ}" if typ != "text" else ""))
            p[k] = f[k]
    if sets:
        await s.run(f"UPDATE fin_recurring SET {', '.join(sets)} WHERE id = CAST(:i AS uuid)", p)


# ---------- сотрудники и зарплата ----------
STAFF_COLS = "f.id, f.user_id, f.name, f.position, f.salary::bigint AS salary, f.percent::float AS percent, f.percent_base, f.active"


async def list_staff(s):
    return await s.fetch(f"SELECT {STAFF_COLS}, u.role AS user_role FROM fin_staff f LEFT JOIN users u ON u.tenant_id = f.tenant_id AND u.id = f.user_id ORDER BY f.active DESC, f.name")


async def get_staff(s, sid):
    return await s.one(f"SELECT {STAFF_COLS} FROM fin_staff f WHERE f.id = CAST(:i AS uuid)", {"i": sid})


async def add_staff(s, tid, f):
    return await s.one(
        "INSERT INTO fin_staff (tenant_id, user_id, name, position, salary, percent, percent_base) VALUES "
        "(CAST(:t AS uuid), CAST(:u AS uuid), :n, :p, CAST(:s AS text)::bigint, CAST(:pc AS text)::numeric, :pb) RETURNING id",
        {"t": tid, "u": f.get("user_id"), "n": f["name"], "p": f.get("position", ""), "s": f.get("salary", 0), "pc": f.get("percent", 0), "pb": f.get("percent_base", "all")})


async def update_staff(s, sid, f):
    sets, p = [], {"i": sid}
    for k, typ in (("name", "text"), ("position", "text"), ("salary", "bigint"), ("percent", "numeric"), ("percent_base", "text"), ("active", "boolean"), ("user_id", "uuid")):
        if k in f:
            sets.append(f"{k} = CAST(:{k} AS text)" + (f"::{typ}" if typ != "text" else ""))
            p[k] = f[k]
    if sets:
        await s.run(f"UPDATE fin_staff SET {', '.join(sets)} WHERE id = CAST(:i AS uuid)", p)


PAY_COLS = ("p.id, p.month, p.staff_id, p.name, p.position, p.base::bigint AS base, p.bonus::bigint AS bonus, p.extra::bigint AS extra, p.penalty::bigint AS penalty, "
            "p.gross::bigint AS gross, p.opv::bigint AS opv, p.vosms::bigint AS vosms, p.ipn::bigint AS ipn, p.net::bigint AS net, p.opvr::bigint AS opvr, "
            "p.so::bigint AS so, p.oosms::bigint AS oosms, p.note, p.status, p.paid_at")


async def payroll_month(s, month):
    return await s.fetch(f"SELECT {PAY_COLS} FROM fin_payroll p WHERE p.month = CAST(:m AS text)::date ORDER BY p.name", {"m": month})


async def payroll_period(s, a, b):
    return await s.fetch(f"SELECT {PAY_COLS} FROM fin_payroll p WHERE p.month BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date", {"a": a, "b": b})


async def get_payroll(s, pid, lock=False):
    return await s.one(f"SELECT {PAY_COLS} FROM fin_payroll p WHERE p.id = CAST(:i AS uuid)" + (" FOR UPDATE" if lock else ""), {"i": pid})


async def upsert_payroll(s, tid, month, st, calc, extra, penalty, note):
    cols = ("base", "bonus", "gross", "opv", "vosms", "ipn", "net", "opvr", "so", "oosms")
    p = {"t": tid, "m": month, "sid": st["id"], "n": st["name"], "pos": st["position"], "ex": extra, "pen": penalty, "note": note, **{k: calc[k] for k in cols}}
    vals = ", ".join(f"CAST(:{k} AS text)::bigint" for k in cols)
    upd = ", ".join(f"{k} = EXCLUDED.{k}" for k in cols)
    return await s.one(
        f"INSERT INTO fin_payroll (tenant_id, month, staff_id, name, position, extra, penalty, note, {', '.join(cols)}) "
        f"VALUES (CAST(:t AS uuid), CAST(:m AS text)::date, CAST(:sid AS uuid), :n, :pos, CAST(:ex AS text)::bigint, CAST(:pen AS text)::bigint, :note, {vals}) "
        f"ON CONFLICT (tenant_id, month, staff_id) DO UPDATE SET name = EXCLUDED.name, position = EXCLUDED.position, extra = EXCLUDED.extra, "
        f"penalty = EXCLUDED.penalty, note = EXCLUDED.note, {upd} WHERE fin_payroll.status = 'accrued' RETURNING id", p)


async def set_payroll_paid(s, pid):
    await s.run("UPDATE fin_payroll SET status = 'paid', paid_at = now() WHERE id = CAST(:i AS uuid)", {"i": pid})


async def delete_payroll(s, pid):
    await s.run("DELETE FROM fin_payroll WHERE id = CAST(:i AS uuid) AND status = 'accrued'", {"i": pid})


async def team_users(s):
    return await s.fetch("SELECT id, name, role FROM users WHERE active ORDER BY name")
