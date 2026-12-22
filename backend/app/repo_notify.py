"""Лента уведомлений: что сделали другие сотрудники студии (заказы и ручные движения склада).
Свои действия в ленту не попадают. Изоляция студий — RLS на order_events, stock_moves, orders, stock_items, users."""

# Категория события: флористы (прочитал, собрал, вопрос), склад, остальное — заказы.
_FEED = """
WITH feed AS (
  SELECT 'o' || e.id AS id, 'order' AS src, e.at, e.actor_name AS actor, e.kind, e.text, e.changes,
         e.order_id, o.number, o.name AS client, NULL::jsonb AS items,
         CASE WHEN e.kind IN ('ack', 'complete', 'question') THEN 'florist' ELSE 'orders' END AS cat
  FROM order_events e JOIN orders o ON o.tenant_id = e.tenant_id AND o.id = e.order_id
  WHERE e.at > now() - interval '14 days' AND e.actor_id IS DISTINCT FROM CAST(:me AS uuid)
  UNION ALL
  -- приход по накладной — одна транзакция, одно время: собираем в одно уведомление
  SELECT 's' || min(m.id), 'stock', m.at, m.actor_name, m.kind, m.reason, '[]'::jsonb,
         NULL, NULL, NULL,
         jsonb_agg(jsonb_build_object('item', i.name, 'unit', i.unit, 'delta', m.delta) ORDER BY i.name), 'stock'
  FROM stock_moves m JOIN stock_items i ON i.tenant_id = m.tenant_id AND i.id = m.item_id
  WHERE m.order_id IS NULL AND m.at > now() - interval '14 days' AND m.actor_id IS DISTINCT FROM CAST(:me AS uuid)
  GROUP BY m.at, m.actor_id, m.actor_name, m.kind, m.reason
)
"""

SEEN = "(SELECT coalesce(notif_seen_at, now() - interval '1 day') FROM users WHERE id = CAST(:me AS uuid))"


async def feed(s, me, cat="all", limit=80):
    return await s.fetch(
        _FEED + f"SELECT feed.*, feed.at > {SEEN} AS unread FROM feed "
        "WHERE CAST(:c AS text) = 'all' OR cat = CAST(:c AS text) ORDER BY at DESC, id DESC LIMIT CAST(:l AS text)::int",
        {"me": me, "c": cat, "l": limit})


async def unread(s, me) -> int:
    row = await s.one(_FEED + f"SELECT count(*)::int AS n FROM feed WHERE at > {SEEN}", {"me": me})
    return row["n"] if row else 0


async def mark_seen(s, me, at):
    """Отмечает прочитанным всё до `at` (время последнего показанного события), но не позже «сейчас» и не назад."""
    await s.run("UPDATE users SET notif_seen_at = greatest(coalesce(notif_seen_at, '-infinity'), least(CAST(:a AS text)::timestamptz, now())) "
                "WHERE id = CAST(:me AS uuid)", {"me": me, "a": at})


async def whatsnew_seen(s, me) -> str:
    row = await s.one("SELECT whatsnew_seen FROM users WHERE id = CAST(:me AS uuid)", {"me": me})
    return row["whatsnew_seen"] if row else ""


async def set_whatsnew_seen(s, me, version):
    await s.run("UPDATE users SET whatsnew_seen = CAST(:v AS text) WHERE id = CAST(:me AS uuid)", {"me": me, "v": version})
