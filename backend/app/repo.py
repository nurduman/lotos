"""SQL-запросы. Все функции получают Session, уже привязанную к студии (RLS)."""
import os
from .domain.rules import FLORIST_FIELDS, OPEN_STATUSES

_FLORIST_SQL = ", ".join(f"'{f}'" for f in sorted(FLORIST_FIELDS))  # константа из кода, не ввод пользователя

ORDER_COLS = """o.id, o.number, o.client_id, o.name, o.phone, o.addr, o.due_date,
  to_char(o.due_time, 'HH24:MI') AS due_time, o.items, o.pack, o.pack_price, o.svc, o.services, o.card, o.comment, o.channel, o.pay, o.price,
  o.recipient_name, o.recipient_phone, o.delivery, o.paid, o.pay_method, o.lines, o.stock_done, o.addr_parts, o.recipient_id, o.bonus_used, o.bonus_accrued, o.reopened,
  o.status, o.rev, o.sent_rev, o.ack_rev, o.created_at, o.updated_at, o.branch_id,
  (SELECT count(*) FROM order_events e WHERE e.tenant_id = o.tenant_id AND e.order_id = o.id AND e.kind = 'edit')::int AS edits,
  (SELECT count(*) FROM order_events e, jsonb_array_elements(e.changes) ch WHERE e.tenant_id = o.tenant_id AND e.order_id = o.id
     AND e.kind = 'edit' AND e.rev > o.sent_rev AND ch->>'field' IN (""" + _FLORIST_SQL + """))::int AS florist_unsent,
  (SELECT CASE WHEN max(e.at) FILTER (WHERE e.kind = 'question') IS NULL THEN 'none'
               WHEN max(e.at) FILTER (WHERE e.kind = 'question') > coalesce(max(e.at) FILTER (WHERE e.kind = 'answer'), '-infinity') THEN 'open'
               ELSE 'answered' END
     FROM order_events e WHERE e.tenant_id = o.tenant_id AND e.order_id = o.id AND e.kind IN ('question', 'answer')) AS question"""


async def current_user(s, user_id):
    return await s.one("SELECT id, tenant_id, email, name, role, also_florist, active, branch_id, pw_ver FROM users WHERE id = CAST(:i AS uuid)", {"i": user_id})


async def tenant_info(s, tid):
    return await s.one("SELECT id, name, is_demo, features, channels, city, first_steps_hidden FROM tenants WHERE id = CAST(:t AS uuid)", {"t": tid})


async def list_orders(s, *, date=None, overdue_before=None, q=None, channel=None, status=None, changed=False, florist=False, branch=None):
    where, p = ["TRUE"], {}
    if branch:
        where.append("o.branch_id = CAST(:br AS uuid)")
        p["br"] = branch
    if date:
        if overdue_before:
            where.append("(o.due_date = CAST(:d AS text)::date OR (o.due_date < CAST(:d AS text)::date AND o.status IN ('new','assembling','ready','delivery')))")
        else:
            where.append("o.due_date = CAST(:d AS text)::date")
        p["d"] = date
    if q:
        where.append("(position(lower(CAST(:q AS text)) in lower(o.name)) > 0 OR position(lower(CAST(:q AS text)) in lower(o.addr)) > 0 "
                     "OR position(lower(CAST(:q AS text)) in lower(o.items)) > 0 OR position(lower(CAST(:q AS text)) in lower(o.lines::text)) > 0 OR position(CAST(:q AS text) in o.phone) > 0 "
                     "OR position(lower(CAST(:q AS text)) in lower(o.recipient_name)) > 0 OR position(CAST(:q AS text) in o.recipient_phone) > 0 "
                     "OR CAST(o.number AS text) = CAST(:q AS text))")
        p["q"] = q
    if channel:
        where.append("o.channel = CAST(:ch AS text)")
        p["ch"] = channel
    if status:
        where.append("o.status = CAST(:st AS text)")
        p["st"] = status
    if changed:
        where.append("(SELECT count(*) FROM order_events e WHERE e.tenant_id = o.tenant_id AND e.order_id = o.id AND e.kind = 'edit') > 0")
    if florist:
        where.append("o.sent_rev > 0 AND o.status IN ('assembling','ready')")
    return await s.fetch(f"SELECT {ORDER_COLS} FROM orders o WHERE {' AND '.join(where)} ORDER BY o.due_date, o.due_time, o.number LIMIT 500", p)


async def get_order(s, oid, lock=False):
    return await s.one(f"SELECT {ORDER_COLS} FROM orders o WHERE o.id = CAST(:i AS uuid)" + (" FOR UPDATE OF o" if lock else ""), {"i": oid})


async def order_events(s, oid):
    return await s.fetch("SELECT id, at, actor_name, kind, rev, text, changes FROM order_events WHERE order_id = CAST(:i AS uuid) ORDER BY at, id", {"i": oid})


async def recent_events(s, limit=100, kind=None):
    return await s.fetch(
        "SELECT e.id, e.at, e.actor_name, e.kind, e.text, e.changes, e.order_id, o.number "
        "FROM order_events e JOIN orders o ON o.tenant_id = e.tenant_id AND o.id = e.order_id "
        "WHERE CAST(:k AS text) IS NULL OR e.kind = CAST(:k AS text) ORDER BY e.at DESC, e.id DESC LIMIT CAST(:l AS text)::int",
        {"l": limit, "k": kind})


async def add_event(s, tid, oid, user, kind, text="", changes=None, rev=None):
    await s.run(
        "INSERT INTO order_events (tenant_id, order_id, actor_id, actor_name, kind, rev, text, changes) "
        "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), CAST(:a AS uuid), :an, :k, CAST(:r AS text)::int, :x, CAST(:c AS text)::jsonb)",
        {"t": tid, "o": oid, "a": user["id"] if user else None, "an": user["name"] if user else "Система", "k": kind, "r": rev, "x": text, "c": changes or []})


async def upsert_client(s, tid, name, phone):
    row = await s.one(
        "INSERT INTO clients (tenant_id, name, phone) VALUES (CAST(:t AS uuid), :n, :p) "
        "ON CONFLICT (tenant_id, phone) WHERE phone <> '' DO UPDATE SET phone = clients.phone RETURNING id",
        {"t": tid, "n": name, "p": phone})
    return row["id"]


async def next_number(s, tid):
    row = await s.one("UPDATE tenants SET next_order = next_order + 1 WHERE id = CAST(:t AS uuid) RETURNING next_order - 1 AS n", {"t": tid})
    return row["n"]


async def xact_lock(s, key: str):
    """Блокировка до конца транзакции по строковому ключу (ключ включает id студии)."""
    await s.one("SELECT 1 AS ok FROM pg_advisory_xact_lock(hashtextextended(CAST(:k AS text), 0))", {"k": key})


async def order_by_form(s, form_id):
    return await s.one(f"SELECT {ORDER_COLS} FROM orders o WHERE o.form_id = CAST(:f AS text)", {"f": form_id})


async def insert_order(s, tid, user, f, client_id, form_id=None):
    n = await next_number(s, tid)
    row = await s.one(
        "INSERT INTO orders (tenant_id, number, client_id, name, phone, addr, due_date, due_time, items, pack, services, card, comment, channel, pay, price, created_by, form_id, "
        "recipient_name, recipient_phone, delivery, paid, pay_method, lines, ext_source, ext_id, addr_parts, recipient_id, bonus_used, branch_id, pack_price, svc) "
        "VALUES (CAST(:t AS uuid), CAST(:n AS text)::int, CAST(:c AS uuid), :name, :phone, :addr, CAST(:d AS text)::date, CAST(:tm AS text)::time, :items, :pack, :services, :card, :comment, :channel, :pay, CAST(:price AS text)::int, CAST(:by AS uuid), CAST(:fid AS text), "
        ":rname, :rphone, :delivery, CAST(:paid AS text)::int, :pmethod, CAST(:lines AS text)::jsonb, CAST(:xs AS text), CAST(:xi AS text), CAST(:ap AS text)::jsonb, CAST(:rid AS text)::uuid, CAST(:bu AS text)::int, CAST(:br AS text)::uuid, CAST(:pp AS text)::int, CAST(:svc AS text)::jsonb) "
        "RETURNING id",
        {"t": tid, "n": n, "c": client_id, "name": f["name"], "phone": f["phone"], "addr": f["addr"], "d": f["due_date"], "tm": f["due_time"],
         "items": f["items"], "pack": f.get("pack", ""), "pp": f.get("pack_price", 0), "services": f.get("services", ""), "card": f.get("card", ""), "comment": f.get("comment", ""),
         "channel": f.get("channel", "Телефон"), "pay": f.get("pay", "Не оплачено"), "price": f.get("price", 0), "by": user["id"], "fid": form_id,
         "rname": f.get("recipient_name", ""), "rphone": f.get("recipient_phone", ""), "delivery": f.get("delivery", "delivery"),
         "paid": f.get("paid", 0), "pmethod": f.get("pay_method", ""), "lines": f.get("lines", []), "xs": f.get("ext_source"), "xi": f.get("ext_id"),
         "ap": f.get("addr_parts", {}), "rid": f.get("recipient_id"), "bu": f.get("bonus_used", 0), "br": f.get("branch_id"), "svc": f.get("svc", [])})
    return row["id"]


async def update_order_fields(s, oid, f, client_id):
    sets, p = ["rev = rev + 1", "updated_at = now()"], {"i": oid}
    cols = {"name": "text", "phone": "text", "addr": "text", "due_date": "date", "due_time": "time", "items": "text", "pack": "text", "pack_price": "int", "services": "text",
            "card": "text", "comment": "text", "channel": "text", "pay": "text", "price": "int",
            "recipient_name": "text", "recipient_phone": "text", "delivery": "text", "paid": "int", "pay_method": "text", "lines": "jsonb", "svc": "jsonb", "addr_parts": "jsonb", "recipient_id": "uuid", "bonus_used": "int"}
    for k, typ in cols.items():
        if k in f:
            sets.append(f"{k} = CAST(:{k} AS text)::{typ}" if typ != "text" else f"{k} = CAST(:{k} AS text)")
            p[k] = f[k]
    if client_id:
        sets.append("client_id = CAST(:cid AS uuid)")
        p["cid"] = client_id
    row = await s.one(f"UPDATE orders SET {', '.join(sets)} WHERE id = CAST(:i AS uuid) RETURNING rev", p)
    return row["rev"]


async def set_order(s, oid, **cols):
    sets, p = ["updated_at = now()"], {"i": oid}
    for k, v in cols.items():
        t = "int" if k in ("sent_rev", "ack_rev", "price", "paid", "bonus_used", "bonus_accrued", "reopened") else "boolean" if k == "stock_done" else "text"
        sets.append(f"{k} = CAST(:{k} AS text)::{t}")
        p[k] = v
    await s.run(f"UPDATE orders SET {', '.join(sets)} WHERE id = CAST(:i AS uuid)", p)


async def open_orders_on(s, date):
    return await s.fetch(f"SELECT {ORDER_COLS} FROM orders o WHERE o.due_date = CAST(:d AS text)::date AND o.status IN {OPEN_STATUSES!r}", {"d": date})


# ---------- клиенты ----------
async def list_clients(s, q=None):
    return await s.fetch(
        "SELECT c.id, c.name, c.phone, c.note, c.birthday, "
        "(SELECT count(*) FROM orders o WHERE o.tenant_id = c.tenant_id AND o.client_id = c.id)::int AS orders_count, "
        "(SELECT coalesce(sum(o.price), 0) FROM orders o WHERE o.tenant_id = c.tenant_id AND o.client_id = c.id AND o.status <> 'cancelled')::int AS total, "
        "(SELECT max(o.due_date) FROM orders o WHERE o.tenant_id = c.tenant_id AND o.client_id = c.id) AS last_order "
        "FROM clients c WHERE (CAST(:q AS text) IS NULL OR position(lower(CAST(:q AS text)) in lower(c.name)) > 0 OR position(CAST(:q AS text) in c.phone) > 0) "
        "ORDER BY last_order DESC NULLS LAST, c.name LIMIT 300", {"q": q})


async def filter_clients(s, f: dict):
    """Клиенты для тёплой продажи (PRD-4): сумма и число ВЫПОЛНЕННЫХ заказов за период, «не заказывал N дней»,
    цветок в составе. Один проход по выполненным заказам периода (индекс orders_client_done_idx)."""
    order = "a_sum DESC, last_order DESC NULLS LAST" if f["sort"] == "sum" else "last_order DESC NULLS LAST, a_sum DESC"
    return await s.fetch(
        "WITH a AS (SELECT o.client_id, sum(o.price)::bigint AS a_sum, count(*)::int AS a_cnt FROM orders o "
        "  WHERE o.status = 'done' AND o.client_id IS NOT NULL AND o.due_date BETWEEN CAST(:f AS text)::date AND CAST(:t AS text)::date "
        "  AND (CAST(:fl AS text) IS NULL OR EXISTS (SELECT 1 FROM jsonb_array_elements(o.lines) l "
        "       WHERE position(lower(CAST(:fl AS text)) in lower(l->>'name')) > 0)) GROUP BY o.client_id), "
        "l AS (SELECT client_id, max(due_date) AS last_order FROM orders WHERE client_id IS NOT NULL AND status <> 'cancelled' GROUP BY client_id) "
        "SELECT c.id, c.name, c.phone, coalesce(a.a_sum, 0)::bigint AS total, coalesce(a.a_cnt, 0)::int AS orders_count, l.last_order, "
        "  (SELECT coalesce(sum(delta), 0)::int FROM bonus_moves b WHERE b.client_id = c.id) AS bonus "
        "FROM clients c LEFT JOIN a ON a.client_id = c.id LEFT JOIN l ON l.client_id = c.id "
        "WHERE coalesce(a.a_sum, 0) >= CAST(:mn AS text)::bigint AND (CAST(:mx AS text) IS NULL OR coalesce(a.a_sum, 0) <= CAST(:mx AS text)::bigint) "
        "  AND coalesce(a.a_cnt, 0) >= CAST(:cnt AS text)::int "
        "  AND (CAST(:idle AS text) IS NULL OR l.last_order IS NULL OR l.last_order <= CAST(:today AS text)::date - CAST(:idle AS text)::int) "
        "  AND (CAST(:fl AS text) IS NULL OR a.client_id IS NOT NULL) "
        f"ORDER BY {order}, c.name LIMIT 500",
        {"f": f["from"], "t": f["to"], "fl": f["flower"], "mn": f["sum_min"], "mx": f["sum_max"], "cnt": f["orders_min"], "idle": f["idle_days"], "today": f["today"]})


async def anniversaries(s, today, ahead=2, window=7):
    """«Год назад заказывал(а)»: выполненный заказ, у которого годовщина в ближайшие ahead дней. Не показываем, если менеджер
    скрыл напоминание или у клиента уже есть заказ в окне ±window дней от годовщины. На клиента и получателя — один, последний."""
    return await s.fetch(
        "WITH c AS (SELECT o.id, o.number, o.client_id, o.name AS client_name, o.phone AS client_phone, o.recipient_name, o.items, o.lines, "
        "  o.due_date, (o.due_date + interval '1 year')::date AS ad FROM orders o "
        "  WHERE o.status = 'done' AND o.client_id IS NOT NULL "
        "  AND o.due_date BETWEEN (CAST(:d AS text)::date - interval '1 year')::date AND (CAST(:d AS text)::date - interval '1 year')::date + CAST(:a AS text)::int "
        "  AND NOT EXISTS (SELECT 1 FROM anniv_hidden h WHERE h.tenant_id = o.tenant_id AND h.order_id = o.id)) "
        "SELECT DISTINCT ON (c.client_id, lower(coalesce(c.recipient_name, ''))) c.*, (c.ad - CAST(:d AS text)::date) AS days_left, cl.name AS client_now "
        "FROM c JOIN clients cl ON cl.id = c.client_id "
        "WHERE c.ad >= CAST(:d AS text)::date AND NOT EXISTS (SELECT 1 FROM orders x WHERE x.client_id = c.client_id AND x.status <> 'cancelled' "
        "  AND x.due_date BETWEEN c.ad - CAST(:w AS text)::int AND c.ad + CAST(:w AS text)::int) "
        "ORDER BY c.client_id, lower(coalesce(c.recipient_name, '')), c.due_date DESC LIMIT 50",
        {"d": str(today), "a": ahead, "w": window})


async def hide_anniversary(s, tid, oid, user):
    await s.run("INSERT INTO anniv_hidden (tenant_id, order_id, actor_name) VALUES (CAST(:t AS uuid), CAST(:o AS uuid), :n) ON CONFLICT DO NOTHING",
                {"t": tid, "o": oid, "n": user["name"]})


async def get_client(s, cid):
    return await s.one("SELECT id, name, phone, note, birthday, discount_pct FROM clients WHERE id = CAST(:i AS uuid)", {"i": cid})


async def client_orders(s, cid):
    return await s.fetch(f"SELECT {ORDER_COLS} FROM orders o WHERE o.client_id = CAST(:i AS uuid) ORDER BY o.due_date DESC, o.due_time DESC LIMIT 100", {"i": cid})


async def update_client(s, cid, note, birthday):
    return await s.one("UPDATE clients SET note = :n, birthday = CAST(:b AS text)::date WHERE id = CAST(:i AS uuid) RETURNING id, name, phone, note, birthday",
                       {"i": cid, "n": note, "b": birthday})


# ---------- профили: получатели, даты, аналитика ----------
async def upsert_recipient(s, tid, client_id, name, phone):
    """Получатель заказчика: по телефону, а без телефона — по имени. Имя обновляется, если пришло новое."""
    if not client_id or not (name or phone):
        return None
    if phone:
        row = await s.one(
            "INSERT INTO recipients (tenant_id, client_id, name, phone) VALUES (CAST(:t AS uuid), CAST(:c AS uuid), :n, :p) "
            "ON CONFLICT (tenant_id, client_id, phone) WHERE phone <> '' DO UPDATE "
            "SET name = CASE WHEN EXCLUDED.name <> '' THEN EXCLUDED.name ELSE recipients.name END RETURNING id",
            {"t": tid, "c": client_id, "n": name, "p": phone})
    else:
        row = await s.one(
            "INSERT INTO recipients (tenant_id, client_id, name, phone) VALUES (CAST(:t AS uuid), CAST(:c AS uuid), :n, '') "
            "ON CONFLICT (tenant_id, client_id, lower(name)) WHERE phone = '' DO UPDATE SET name = recipients.name RETURNING id",
            {"t": tid, "c": client_id, "n": name})
    return row["id"]


_REC_STATS = ("(SELECT count(*) FROM orders o WHERE o.tenant_id = r.tenant_id AND o.recipient_id = r.id AND o.status <> 'cancelled')::int AS orders_count, "
              "(SELECT coalesce(sum(o.price), 0) FROM orders o WHERE o.tenant_id = r.tenant_id AND o.recipient_id = r.id AND o.status <> 'cancelled')::bigint AS total, "
              "(SELECT max(o.due_date) FROM orders o WHERE o.tenant_id = r.tenant_id AND o.recipient_id = r.id AND o.status <> 'cancelled') AS last_order")


async def list_recipients(s, client_id):
    return await s.fetch(f"SELECT r.id, r.client_id, r.name, r.phone, r.note, {_REC_STATS} FROM recipients r "
                         "WHERE r.client_id = CAST(:c AS uuid) ORDER BY last_order DESC NULLS LAST, r.name", {"c": client_id})


async def get_recipient(s, rid):
    return await s.one(f"SELECT r.id, r.client_id, r.name, r.phone, r.note, {_REC_STATS}, c.name AS client_name, c.phone AS client_phone "
                       "FROM recipients r JOIN clients c ON c.tenant_id = r.tenant_id AND c.id = r.client_id WHERE r.id = CAST(:i AS uuid)", {"i": rid})


async def recipient_orders(s, rid):
    return await s.fetch(f"SELECT {ORDER_COLS} FROM orders o WHERE o.recipient_id = CAST(:i AS uuid) ORDER BY o.due_date DESC, o.due_time DESC LIMIT 100", {"i": rid})


async def update_recipient(s, rid, name, note):
    return await s.one("UPDATE recipients SET name = :n, note = :x WHERE id = CAST(:i AS uuid) RETURNING id, client_id, name, phone, note",
                       {"i": rid, "n": name, "x": note})


async def client_stats(s, cid):
    """Аналитика заказчика: только заказы, которые не отменены. Деньги — целые тенге (bigint)."""
    return await s.one(
        "SELECT count(*)::int AS orders_count, coalesce(sum(price), 0)::bigint AS total, "
        "coalesce(round(avg(price)), 0)::bigint AS avg_check, min(due_date) AS first_order, max(due_date) AS last_order, "
        "coalesce(sum(greatest(price - paid, 0)), 0)::bigint AS unpaid, "
        "CASE WHEN count(DISTINCT due_date) > 2 THEN round((max(due_date) - min(due_date))::numeric / (count(DISTINCT due_date) - 1))::int END AS every_days, "
        "(SELECT count(*) FROM orders x WHERE x.client_id = CAST(:c AS uuid) AND x.status = 'cancelled')::int AS cancelled, "
        "(SELECT channel FROM orders x WHERE x.client_id = CAST(:c AS uuid) AND x.status <> 'cancelled' GROUP BY channel ORDER BY count(*) DESC, max(x.due_date) DESC LIMIT 1) AS top_channel "
        "FROM orders WHERE client_id = CAST(:c AS uuid) AND status <> 'cancelled'", {"c": cid})


async def client_favorites(s, cid, limit=5):
    """Что заказчик берёт чаще всего: позиции со склада из прошлых заказов."""
    return await s.fetch(
        "SELECT l->>'name' AS name, sum((l->>'qty')::int)::int AS qty, count(DISTINCT o.id)::int AS orders FROM orders o, jsonb_array_elements(o.lines) l "
        "WHERE o.client_id = CAST(:c AS uuid) AND o.status <> 'cancelled' GROUP BY l->>'name' ORDER BY orders DESC, qty DESC LIMIT CAST(:n AS text)::int",
        {"c": cid, "n": limit})


async def client_addresses(s, cid, limit=10):
    return await s.fetch(
        "SELECT addr, addr_parts, recipient_name, cnt, last FROM (SELECT DISTINCT ON (lower(o.addr)) o.addr, o.addr_parts, o.recipient_name, "
        " count(*) OVER (PARTITION BY lower(o.addr))::int AS cnt, max(o.due_date) OVER (PARTITION BY lower(o.addr)) AS last "
        " FROM orders o WHERE o.client_id = CAST(:c AS uuid) AND o.delivery = 'delivery' AND o.addr <> '' AND o.status <> 'cancelled' "
        " ORDER BY lower(o.addr), o.due_date DESC) a ORDER BY last DESC LIMIT CAST(:n AS text)::int", {"c": cid, "n": limit})


DATE_COLS = ("d.id, d.client_id, d.recipient_id, d.title, d.month, d.day, d.year, d.remind_days, d.done_year, "
             "coalesce(r.name, '') AS recipient_name")


async def list_dates(s, cid):
    return await s.fetch(f"SELECT {DATE_COLS} FROM client_dates d LEFT JOIN recipients r ON r.tenant_id = d.tenant_id AND r.id = d.recipient_id "
                         "WHERE d.client_id = CAST(:c AS uuid) ORDER BY d.month, d.day", {"c": cid})


async def add_date(s, tid, cid, f):
    return await s.one(
        "INSERT INTO client_dates (tenant_id, client_id, recipient_id, title, month, day, year, remind_days) "
        "VALUES (CAST(:t AS uuid), CAST(:c AS uuid), CAST(:r AS text)::uuid, :ti, CAST(:m AS text)::smallint, CAST(:d AS text)::smallint, "
        "CAST(:y AS text)::smallint, CAST(:rd AS text)::smallint) RETURNING id",
        {"t": tid, "c": cid, "r": f.get("recipient_id"), "ti": f["title"], "m": f["month"], "d": f["day"], "y": f.get("year"), "rd": f.get("remind_days", 3)})


async def delete_date(s, cid, did):
    return await s.one("DELETE FROM client_dates WHERE id = CAST(:i AS uuid) AND client_id = CAST(:c AS uuid) RETURNING id", {"i": did, "c": cid})


async def set_date_done(s, did, year):
    return await s.one("UPDATE client_dates SET done_year = CAST(:y AS text)::smallint WHERE id = CAST(:i AS uuid) RETURNING id", {"i": did, "y": year})


async def all_dates(s):
    """Все даты студии с заказчиком, получателем и последним заказом для этого человека (для «Скоро праздники»)."""
    return await s.fetch(
        f"SELECT {DATE_COLS}, c.name AS client_name, c.phone AS client_phone, coalesce(r.phone, '') AS recipient_phone, "
        "(SELECT o.id FROM orders o WHERE o.tenant_id = d.tenant_id AND o.client_id = d.client_id AND o.status <> 'cancelled' "
        "   AND (d.recipient_id IS NULL OR o.recipient_id = d.recipient_id) ORDER BY o.due_date DESC LIMIT 1) AS last_order_id "
        "FROM client_dates d JOIN clients c ON c.tenant_id = d.tenant_id AND c.id = d.client_id "
        "LEFT JOIN recipients r ON r.tenant_id = d.tenant_id AND r.id = d.recipient_id")


# ---------- склад ----------
STOCK_COLS = "id, name, unit, kind, qty, min_qty, price, (qty <= min_qty) AS low, branch_id, aliases, last_cost"

# Резерв: сколько каждой позиции обещано в открытые заказы (Новый, Сборка), цветы которых ещё не списаны со склада
_TZ_H = int(os.environ.get("TZ_OFFSET_HOURS", "5"))  # как Settings.tz_offset_hours: Казахстан, UTC+5
_LOCAL_TODAY = f"(now() AT TIME ZONE 'UTC' + interval '{_TZ_H} hours')::date"
RESERVE_SQL = ("SELECT (l->>'item_id')::uuid AS item_id, sum((l->>'qty')::numeric)::int AS qty FROM orders o, jsonb_array_elements(o.lines) l "
               "WHERE o.status IN ('new', 'assembling') AND NOT o.stock_done AND l->>'item_id' IS NOT NULL "
               f"AND o.due_date <= coalesce((SELECT {_LOCAL_TODAY} + t.reserve_days FROM tenants t WHERE t.id = o.tenant_id), 'infinity'::date) GROUP BY 1")


SVC_COLS = "id, name, price, active"


async def list_services(s, active_only=False):
    return await s.fetch(f"SELECT {SVC_COLS} FROM services" + (" WHERE active" if active_only else "") + " ORDER BY NOT active, lower(name)")


async def services_by_ids(s, ids):
    if not ids:
        return []
    return await s.fetch(f"SELECT {SVC_COLS} FROM services WHERE id = ANY(CAST(:ids AS text)::uuid[])", {"ids": "{" + ",".join(ids) + "}"})


async def add_service(s, tid, name, price):
    return await s.one(f"INSERT INTO services (tenant_id, name, price) VALUES (CAST(:t AS uuid), :n, CAST(:p AS text)::int) RETURNING {SVC_COLS}",
                       {"t": tid, "n": name, "p": price})


async def set_service(s, sid, name=None, price=None, active=None):
    return await s.one("UPDATE services SET name = coalesce(CAST(:n AS text), name), price = coalesce(CAST(:p AS text)::int, price), "
                       f"active = coalesce(CAST(:a AS text)::boolean, active) WHERE id = CAST(:i AS uuid) RETURNING {SVC_COLS}",
                       {"i": sid, "n": name, "p": price, "a": None if active is None else ("true" if active else "false")})


async def list_stock(s, branch=None):
    cols = "i.id, i.name, i.unit, i.kind, i.qty, i.min_qty, i.price, (i.qty <= i.min_qty) AS low, i.branch_id, i.aliases, i.last_cost"
    return await s.fetch(f"WITH r AS ({RESERVE_SQL}) SELECT {cols}, coalesce(r.qty, 0) AS reserved, i.qty - coalesce(r.qty, 0) AS free "
                         "FROM stock_items i LEFT JOIN r ON r.item_id = i.id "
                         "WHERE (CAST(:b AS text) IS NULL OR i.branch_id = CAST(:b AS text)::uuid) ORDER BY i.kind, low DESC, i.name", {"b": branch})


async def allow_negative(s, tid) -> bool:
    row = await s.one("SELECT allow_negative_stock AS v FROM tenants WHERE id = CAST(:t AS uuid)", {"t": tid})
    return bool(row and row["v"])


async def reserve_days(s, tid):
    row = await s.one("SELECT reserve_days AS v FROM tenants WHERE id = CAST(:t AS uuid)", {"t": tid})
    return row["v"] if row else None


async def set_reserve_days(s, tid, v):
    await s.run("UPDATE tenants SET reserve_days = CAST(:v AS text)::int WHERE id = CAST(:t AS uuid)", {"t": tid, "v": v})


async def stock_doc(s, did, lock=False):
    return await s.one("SELECT id, kind, number, supplier, reason, total, account, branch_id, cancelled_at FROM stock_docs WHERE id = CAST(:i AS uuid)"
                       + (" FOR UPDATE" if lock else ""), {"i": did})


async def doc_moves(s, did):
    """Строки документа: что пришло по каждой позиции (сумма движений документа, отмена уже учтена)."""
    return await s.fetch("SELECT m.item_id, sum(m.delta)::int AS qty, i.name, i.unit FROM stock_moves m JOIN stock_items i ON i.tenant_id = m.tenant_id AND i.id = m.item_id "
                         "WHERE m.doc_id = CAST(:d AS uuid) GROUP BY m.item_id, i.name, i.unit ORDER BY m.item_id", {"d": did})


async def cancel_stock_doc(s, did, user, reason):
    await s.run("UPDATE stock_docs SET cancelled_at = now(), cancelled_by = :n, cancel_reason = :r WHERE id = CAST(:i AS uuid)",
                {"i": did, "n": user["name"][:80], "r": reason})


async def losses(s, start, end, branch=None):
    """Потери за период (PRD-2): списания не по заказам и не отмены накладных. Сумма — по закупочной цене в момент списания;
    у старых списаний без неё — по текущей последней закупочной цене позиции (estimated)."""
    return await s.fetch(
        "SELECT coalesce(nullif(d.reason, ''), nullif(m.reason, ''), 'Без причины') AS reason, i.id AS item_id, i.name, i.unit, "
        "  -sum(m.delta)::int AS qty, -sum(m.delta * coalesce(m.unit_cost, i.last_cost))::bigint AS amount, bool_or(m.unit_cost IS NULL) AS estimated "
        "FROM stock_moves m JOIN stock_items i ON i.tenant_id = m.tenant_id AND i.id = m.item_id "
        "LEFT JOIN stock_docs d ON d.tenant_id = m.tenant_id AND d.id = m.doc_id "
        "WHERE m.kind = 'writeoff' AND m.order_id IS NULL AND (m.doc_id IS NULL OR d.kind = 'writeoff') "
        f"AND (m.at AT TIME ZONE 'UTC' + interval '{_TZ_H} hours')::date BETWEEN CAST(:a AS text)::date AND CAST(:b AS text)::date "
        "AND (CAST(:br AS text) IS NULL OR i.branch_id = CAST(:br AS text)::uuid) "
        "GROUP BY 1, i.id, i.name, i.unit ORDER BY amount DESC, qty DESC", {"a": start, "b": end, "br": branch})


async def set_allow_negative(s, tid, v: bool):
    await s.run("UPDATE tenants SET allow_negative_stock = CAST(:v AS text)::boolean WHERE id = CAST(:t AS uuid)", {"t": tid, "v": "true" if v else "false"})


async def add_stock_doc(s, tid, user, *, kind, lines, number="", supplier="", reason="", note="", total=0, doc_total=None, account="", branch=None, idem=None,
                        doc_date=None):
    """Шапка накладной или акта. None — документ с этим ключом повтора уже проведён (второй клик, повтор запроса)."""
    return await s.one(
        "INSERT INTO stock_docs (tenant_id, kind, number, supplier, reason, note, lines, total, doc_total, account, branch_id, idem, actor_id, actor_name, doc_date) "
        "VALUES (CAST(:t AS uuid), :k, :num, :sup, :r, :n, CAST(:l AS text)::int, CAST(:tot AS text)::bigint, CAST(:dt AS text)::bigint, :acc, "
        "CAST(:b AS text)::uuid, CAST(:idem AS text), CAST(:a AS uuid), :an, CAST(:dd AS text)::date) "
        "ON CONFLICT (tenant_id, idem) WHERE idem IS NOT NULL DO NOTHING RETURNING id",
        {"t": tid, "k": kind, "num": number, "sup": supplier, "r": reason, "n": note, "l": lines, "tot": total, "dt": doc_total, "acc": account,
         "b": branch, "idem": idem, "a": user["id"], "an": user["name"], "dd": doc_date})


async def stock_docs(s, limit=50, branch=None):
    return await s.fetch("SELECT id, kind, number, supplier, reason, note, lines, total, doc_total, account, actor_name, at, doc_date, cancelled_at, cancelled_by, cancel_reason FROM stock_docs "
                         "WHERE (CAST(:b AS text) IS NULL OR branch_id = CAST(:b AS text)::uuid) ORDER BY at DESC LIMIT CAST(:l AS text)::int",
                         {"l": limit, "b": branch})


async def set_last_cost(s, item_id, cost):
    await s.run("UPDATE stock_items SET last_cost = CAST(:c AS text)::int WHERE id = CAST(:i AS uuid)", {"i": item_id, "c": cost})


async def add_stock_item(s, tid, name, unit, qty, min_qty, price=0, kind="flower", branch=None, aliases=""):
    return await s.one("INSERT INTO stock_items (tenant_id, name, unit, qty, min_qty, price, kind, branch_id, aliases) VALUES (CAST(:t AS uuid), :n, :u, CAST(:q AS text)::int, CAST(:m AS text)::int, CAST(:p AS text)::int, :k, CAST(:b AS text)::uuid, :a) "
                       f"RETURNING {STOCK_COLS}", {"t": tid, "n": name, "u": unit, "q": qty, "m": min_qty, "p": price, "k": kind, "b": branch, "a": aliases})


async def set_stock_item(s, item_id, price=None, kind=None, aliases=None):
    return await s.one("UPDATE stock_items SET price = coalesce(CAST(:p AS text)::int, price), kind = coalesce(CAST(:k AS text), kind), "
                       "aliases = coalesce(CAST(:a AS text), aliases) "
                       f"WHERE id = CAST(:i AS uuid) RETURNING {STOCK_COLS}", {"i": item_id, "p": price, "k": kind, "a": aliases})


async def stock_by_ids(s, ids):
    """Позиции склада текущей студии по списку id (RLS не пропустит чужие)."""
    if not ids:
        return []
    return await s.fetch("SELECT id, name, unit, qty, price, kind, branch_id, last_cost FROM stock_items WHERE id = ANY(CAST(:ids AS text)::uuid[])", {"ids": "{" + ",".join(ids) + "}"})


async def stock_change(s, tid, user, item_id, delta, kind, reason, order_id=None, doc_id=None, unit_cost=None, allow_negative=False):
    """allow_negative — студия разрешила минус по складу: остаток может уйти ниже нуля (продали раньше накладной)."""
    cond = "" if allow_negative else " AND qty + CAST(:d AS text)::int >= 0"
    row = await s.one(f"UPDATE stock_items SET qty = qty + CAST(:d AS text)::int WHERE id = CAST(:i AS uuid){cond} "
                      f"RETURNING {STOCK_COLS}", {"i": item_id, "d": delta})
    if row:
        await s.run("INSERT INTO stock_moves (tenant_id, item_id, delta, kind, reason, actor_id, actor_name, order_id, doc_id, unit_cost) "
                    "VALUES (CAST(:t AS uuid), CAST(:i AS uuid), CAST(:d AS text)::int, :k, :r, CAST(:a AS uuid), :an, CAST(:o AS text)::uuid, "
                    "CAST(:doc AS text)::uuid, CAST(:uc AS text)::int)",
                    {"t": tid, "i": item_id, "d": delta, "k": kind, "r": reason, "a": user["id"], "an": user["name"], "o": order_id, "doc": doc_id, "uc": unit_cost})
    return row


async def order_stock_net(s, order_id) -> dict:
    """Сколько каждой позиции сейчас списано по заказу (списания минус возвраты): {item_id: qty}."""
    rows = await s.fetch("SELECT item_id, -sum(delta)::int AS qty FROM stock_moves WHERE order_id = CAST(:o AS uuid) GROUP BY item_id", {"o": order_id})
    return {str(r["item_id"]): r["qty"] for r in rows if r["qty"]}


async def stock_item(s, item_id, lock=False):
    """lock=True — до конца транзакции: остаток, прочитанный для списания, никто не изменит параллельно."""
    return await s.one("SELECT id, name, unit, qty, branch_id, last_cost FROM stock_items WHERE id = CAST(:i AS uuid)" + (" FOR UPDATE" if lock else ""), {"i": item_id})


async def stock_moves(s, limit=80, branch=None):
    return await s.fetch("SELECT m.id, m.at, m.delta, m.kind, m.reason, m.actor_name, i.name AS item, i.unit "
                         "FROM stock_moves m JOIN stock_items i ON i.tenant_id = m.tenant_id AND i.id = m.item_id "
                         "WHERE (CAST(:b AS text) IS NULL OR i.branch_id = CAST(:b AS text)::uuid) "
                         "ORDER BY m.at DESC, m.id DESC LIMIT CAST(:l AS text)::int", {"l": limit, "b": branch})


# ---------- площадки ----------
async def get_integration(s, kind):
    return await s.one("SELECT kind, token_enc, token_tail, enabled, last_sync, last_ok, last_error, imported FROM integrations WHERE kind = CAST(:k AS text)", {"k": kind})


async def save_integration(s, tid, kind, token_enc, tail):
    await s.run("INSERT INTO integrations (tenant_id, kind, token_enc, token_tail) VALUES (CAST(:t AS uuid), CAST(:k AS text), :e, :tail) "
                "ON CONFLICT (tenant_id, kind) DO UPDATE SET token_enc = EXCLUDED.token_enc, token_tail = EXCLUDED.token_tail, enabled = true, "
                "last_error = '', updated_at = now()", {"t": tid, "k": kind, "e": token_enc, "tail": tail})


async def set_integration(s, kind, **cols):
    sets, p = ["updated_at = now()"], {"k": kind}
    for k, v in cols.items():
        if k == "imported_add":
            sets.append("imported = imported + CAST(:ia AS text)::int"); p["ia"] = v
        elif k in ("last_sync", "last_ok"):
            sets.append(f"{k} = now()")
        elif k == "enabled":
            sets.append("enabled = CAST(:en AS text)::boolean"); p["en"] = v
        elif k == "last_error":
            sets.append("last_error = CAST(:le AS text)"); p["le"] = v
    await s.run(f"UPDATE integrations SET {', '.join(sets)} WHERE kind = CAST(:k AS text)", p)


async def claim_sync(s, kind, min_seconds):
    """Отмечает начало проверки, если прошлая была не раньше min_seconds назад. Под блокировкой строки —
    два окна менеджеров не загрузят одно и то же одновременно."""
    return await s.one("UPDATE integrations SET last_sync = now() WHERE kind = CAST(:k AS text) AND enabled "
                       "AND (last_sync IS NULL OR last_sync < now() - make_interval(secs => CAST(:m AS text)::int)) RETURNING token_enc",
                       {"k": kind, "m": min_seconds})


async def delete_integration(s, kind):
    await s.run("DELETE FROM integrations WHERE kind = CAST(:k AS text)", {"k": kind})


async def order_by_ext(s, source, ext_id):
    return await s.one("SELECT id FROM orders WHERE ext_source = CAST(:s AS text) AND ext_id = CAST(:x AS text)", {"s": source, "x": ext_id})


# ---------- команда ----------
async def list_team(s):
    return await s.fetch("SELECT id, name, email, role, also_florist, active, branch_id FROM users ORDER BY array_position(ARRAY['director','manager','florist'], role), name")


async def add_user(s, tid, email, name, role, pw_hash, also_florist=False):
    return await s.one("INSERT INTO users (tenant_id, email, name, role, pw_hash, also_florist) VALUES (CAST(:t AS uuid), lower(:e), :n, :r, :h, CAST(:f AS text)::boolean) "
                       "RETURNING id, name, email, role, also_florist, active",
                       {"t": tid, "e": email, "n": name, "r": role, "h": pw_hash, "f": also_florist})


async def set_user_roles(s, uid, role, also_florist):
    return await s.one("UPDATE users SET role = CAST(:r AS text), also_florist = CAST(:f AS text)::boolean WHERE id = CAST(:i AS uuid) "
                       "RETURNING id, name, email, role, also_florist, active", {"i": uid, "r": role, "f": also_florist})


async def set_channels(s, tid, channels):
    await s.run("UPDATE tenants SET channels = ARRAY(SELECT jsonb_array_elements_text(CAST(:c AS text)::jsonb)) WHERE id = CAST(:t AS uuid)",
                {"t": tid, "c": channels})


async def set_city(s, tid, city):
    await s.run("UPDATE tenants SET city = CAST(:c AS text) WHERE id = CAST(:t AS uuid)", {"t": tid, "c": city})


async def address_history(s, q, city, limit=5):
    """Адреса прошлых заказов студии, где улица и дом содержат все слова q (для подсказки — работает и без 2GIS)."""
    return await s.fetch(
        "SELECT addr_parts AS parts, addr FROM (SELECT DISTINCT ON (lower(o.addr)) o.addr_parts, o.addr, o.created_at FROM orders o "
        " WHERE o.addr_parts <> '{}'::jsonb AND coalesce(o.addr_parts->>'city', '') IN ('', CAST(:city AS text)) "
        " AND NOT EXISTS (SELECT 1 FROM unnest(string_to_array(lower(CAST(:q AS text)), ' ')) w "  # каждое слово запроса — в улице или доме
        "   WHERE position(w in lower(concat_ws(' ', o.addr_parts->>'street', o.addr_parts->>'house'))) = 0) "
        " ORDER BY lower(o.addr), o.created_at DESC) h ORDER BY created_at DESC LIMIT CAST(:n AS text)::int",
        {"q": q, "city": city, "n": limit})


async def set_user_active(s, uid, active):
    return await s.one("UPDATE users SET active = CAST(:a AS text)::boolean WHERE id = CAST(:i AS uuid) RETURNING id, name, email, role, also_florist, active", {"i": uid, "a": active})


# ---------- без tenant-контекста ----------
async def auth_by_email(s, email):
    return await s.one("SELECT * FROM auth_user_by_email(:e)", {"e": email})


async def auth_demo(s, role):
    return await s.one("SELECT * FROM auth_demo_user(:r)", {"r": role})


async def register_studio(s, studio, email, name, pw_hash, demo=False, role="director"):
    return await s.one("SELECT * FROM register_studio(CAST(:s AS text), CAST(:e AS text), CAST(:n AS text), CAST(:h AS text), CAST(:d AS text)::boolean, CAST(:r AS text))",
                       {"s": studio, "e": email, "n": name, "h": pw_hash, "d": demo, "r": role})


# ---------------- замеры для экспериментов ----------------
async def track(s, tid, uid, name, props=None):
    await s.run("INSERT INTO product_events (tenant_id, user_id, name, props) VALUES (CAST(:t AS uuid), CAST(:u AS uuid), :n, CAST(:p AS text)::jsonb)",
                {"t": tid, "u": uid, "n": name, "p": props or {}})


async def parse_log_add(s, tid, uid, version, tags, missing, digests):
    # хвосты: сравнительные отпечатки несохранённых разборов живут не дольше суток
    await s.run("UPDATE parse_log SET digests = NULL WHERE digests IS NOT NULL AND order_id IS NULL AND created_at < now() - interval '1 day'")
    row = await s.one(
        "INSERT INTO parse_log (tenant_id, user_id, version, tags, missing, digests) VALUES (CAST(:t AS uuid), CAST(:u AS uuid), :v, "
        "CAST(:g AS text)::jsonb, CAST(:m AS text)::jsonb, CAST(:d AS text)::jsonb) RETURNING id",
        {"t": tid, "u": uid, "v": version, "g": tags, "m": missing, "d": digests})
    return row["id"]


async def parse_log_open(s, pid):
    return await s.one("SELECT id, digests FROM parse_log WHERE id = CAST(:i AS uuid) AND order_id IS NULL AND digests IS NOT NULL FOR UPDATE", {"i": pid})


async def parse_log_link(s, pid, oid, kept, changed):
    await s.run("UPDATE parse_log SET order_id = CAST(:o AS uuid), saved_at = now(), kept = CAST(:k AS text)::jsonb, "
                "changed = CAST(:c AS text)::jsonb, digests = NULL WHERE id = CAST(:i AS uuid)",
                {"i": pid, "o": oid, "k": kept, "c": changed})


# ---------- скидки и бонусы ----------
async def loyalty(s, tid):
    return await s.one("SELECT cashback_pct, bonus_max_pct FROM tenants WHERE id = CAST(:t AS uuid)", {"t": tid})


async def set_loyalty(s, tid, cashback, max_pct):
    return await s.one("UPDATE tenants SET cashback_pct = CAST(:c AS text)::numeric, bonus_max_pct = CAST(:m AS text)::int WHERE id = CAST(:t AS uuid) "
                       "RETURNING cashback_pct, bonus_max_pct", {"t": tid, "c": cashback, "m": max_pct})


async def bonus_balance(s, client_id, lock=False) -> int:
    """Баланс бонусов клиента = сумма движений. lock=True блокирует клиента до конца транзакции: два списания не пройдут вместе."""
    if lock:
        await s.one("SELECT id FROM clients WHERE id = CAST(:c AS uuid) FOR UPDATE", {"c": client_id})
    row = await s.one("SELECT coalesce(sum(delta), 0)::int AS b FROM bonus_moves WHERE client_id = CAST(:c AS uuid)", {"c": client_id})
    return row["b"]


async def add_bonus(s, tid, user, client_id, delta, kind, note="", order_id=None):
    await s.run("INSERT INTO bonus_moves (tenant_id, client_id, order_id, delta, kind, note, actor_id, actor_name) VALUES (CAST(:t AS uuid), CAST(:c AS uuid), "
                "CAST(:o AS text)::uuid, CAST(:d AS text)::int, :k, :n, CAST(:a AS text)::uuid, :an)",
                {"t": tid, "c": client_id, "o": order_id, "d": delta, "k": kind, "n": note[:200], "a": user["id"] if user else None, "an": user["name"] if user else "Система"})


async def bonus_moves(s, client_id, limit=30):
    return await s.fetch("SELECT b.id, b.at, b.delta, b.kind, b.note, b.actor_name, b.order_id, o.number FROM bonus_moves b "
                         "LEFT JOIN orders o ON o.tenant_id = b.tenant_id AND o.id = b.order_id WHERE b.client_id = CAST(:c AS uuid) "
                         "ORDER BY b.at DESC LIMIT CAST(:l AS text)::int", {"c": client_id, "l": limit})


async def client_by_phone(s, phone):
    return await s.one("SELECT c.id, c.name, c.phone, c.discount_pct, (SELECT count(*) FROM orders o WHERE o.tenant_id = c.tenant_id AND o.client_id = c.id "
                       "AND o.status <> 'cancelled')::int AS orders_count FROM clients c WHERE c.phone = :p", {"p": phone})


async def set_discount(s, client_id, pct):
    return await s.one("UPDATE clients SET discount_pct = CAST(:d AS text)::int WHERE id = CAST(:c AS uuid) RETURNING id, discount_pct", {"c": client_id, "d": pct})
