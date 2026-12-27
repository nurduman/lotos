"""Метрики продуктовых экспериментов (Э1 разбор сообщения, Э2 черновик формы, Э3 чек-лист новой студии).

Запуск (нужен адрес владельца БД — он видит данные всех студий, демо-студия исключается):
  MIGRATE_DATABASE_URL=postgresql://owner:pass@host:5432/db python3 scripts/metrics.py --from 2026-12-01 --to 2026-12-15
  python3 scripts/metrics.py --dsn postgresql://... --days 14 --json

Период — по времени события в часовом поясе студий (Asia/Almaty, UTC+5), граница «до» не включается.
"""
import argparse
import asyncio
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

import asyncpg

TZ = "Asia/Almaty"

# Общая часть: период и реальные (не демо) студии
PERIOD = f"(x.created_at AT TIME ZONE '{TZ}')::date >= $1::date AND (x.created_at AT TIME ZONE '{TZ}')::date < $2::date"

Q = {
    # ---------- Э1: разбор сообщения ----------
    "e1_parse": f"""
        SELECT x.version,
               count(*) AS parses,
               count(x.order_id) AS saved,
               sum(chat.n) FILTER (WHERE x.order_id IS NOT NULL) AS chat_fields,
               sum(chat.kept) FILTER (WHERE x.order_id IS NOT NULL) AS chat_kept,
               count(*) FILTER (WHERE x.order_id IS NOT NULL AND chat.n > 0 AND chat.kept = chat.n) AS all_kept,
               count(*) FILTER (WHERE x.order_id IS NOT NULL AND chat.n > 0) AS with_chat,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM x.saved_at - x.created_at))
                   FILTER (WHERE x.order_id IS NOT NULL) AS median_sec
        FROM parse_log x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        CROSS JOIN LATERAL (
            SELECT count(*) AS n, count(*) FILTER (WHERE coalesce(x.kept, '[]'::jsonb) ? g.key) AS kept
            FROM jsonb_each_text(x.tags) g WHERE g.value = 'chat') chat
        WHERE {PERIOD}
        GROUP BY x.version ORDER BY x.version""",
    # какие поля «из чата» менеджеры исправляют чаще всего
    "e1_changed_fields": f"""
        SELECT f AS field, count(*) AS n
        FROM parse_log x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        CROSS JOIN LATERAL jsonb_array_elements_text(coalesce(x.changed, '[]'::jsonb)) f
        WHERE {PERIOD} AND x.order_id IS NOT NULL AND x.tags ->> f = 'chat'
        GROUP BY f ORDER BY n DESC""",
    # исправления времени и адреса в первые 24 часа после создания (по журналу заказа, есть и в старых данных)
    "e1_fixes": f"""
        SELECT count(*) AS orders,
               count(*) FILTER (WHERE fx.time_fix) AS time_fixed,
               count(*) FILTER (WHERE fx.addr_fix) AS addr_fixed,
               count(*) FILTER (WHERE pl.id IS NOT NULL) AS from_chat,
               count(*) FILTER (WHERE pl.id IS NOT NULL AND (fx.time_fix OR fx.addr_fix)) AS from_chat_fixed
        FROM orders x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        LEFT JOIN parse_log pl ON pl.order_id = x.id
        CROSS JOIN LATERAL (
            SELECT bool_or(jsonb_path_exists(e.changes, '$[*] ? (@.field == "due_time")')) AS time_fix,
                   bool_or(jsonb_path_exists(e.changes, '$[*] ? (@.field == "addr")')) AS addr_fix
            FROM order_events e
            WHERE e.order_id = x.id AND e.kind = 'edit' AND e.at < x.created_at + interval '24 hours') fx
        WHERE {PERIOD}""",
    # ---------- Э2: завершение формы ----------
    "e2_forms": f"""
        WITH started AS (
            SELECT DISTINCT x.props ->> 'form' AS form, x.props ->> 'form_id' AS fid
            FROM product_events x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
            WHERE x.name = 'form_started' AND {PERIOD}),
        done AS (
            SELECT DISTINCT x.props ->> 'form_id' AS fid
            FROM product_events x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
            WHERE x.name IN ('order_saved', 'order_edited') AND x.props ? 'form_id'
              AND (x.created_at AT TIME ZONE '{TZ}')::date >= $1::date
              AND (x.created_at AT TIME ZONE '{TZ}')::date < $2::date + 1)
        SELECT s.form, count(*) AS started, count(d.fid) AS completed
        FROM started s LEFT JOIN done d ON d.fid = s.fid
        GROUP BY s.form ORDER BY s.form""",
    "e2_events": f"""
        SELECT x.name, coalesce(x.props ->> 'answer', '') AS answer, count(*) AS n
        FROM product_events x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        WHERE x.name IN ('draft_restored', 'leave_prompt') AND {PERIOD}
        GROUP BY 1, 2 ORDER BY 1, 2""",
    # ---------- Э3: активация новых студий ----------
    "e3_activation": f"""
        SELECT coalesce(x.props ->> 'onboarding', 'все') AS grp,
               count(*) AS studios,
               count(*) FILTER (WHERE a.first_order < x.created_at + interval '1 day') AS first_day,
               count(*) FILTER (WHERE now() >= x.created_at + interval '7 days') AS mature,
               count(*) FILTER (WHERE now() >= x.created_at + interval '7 days' AND a.orders >= 3 AND a.staff >= 1) AS activated,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM a.first_order - x.created_at) / 3600)
                   FILTER (WHERE a.first_order IS NOT NULL) AS median_hours_to_first_order
        FROM product_events x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        CROSS JOIN LATERAL (
            SELECT (SELECT count(*) FROM orders o WHERE o.tenant_id = x.tenant_id AND o.created_at < x.created_at + interval '7 days') AS orders,
                   (SELECT min(o.created_at) FROM orders o WHERE o.tenant_id = x.tenant_id) AS first_order,
                   (SELECT count(*) FROM users u WHERE u.tenant_id = x.tenant_id AND u.id <> x.user_id AND u.active
                      AND u.created_at < x.created_at + interval '7 days') AS staff) a
        WHERE x.name = 'studio_registered' AND {PERIOD}
        GROUP BY 1 ORDER BY 1""",
    "e3_steps": f"""
        SELECT x.name, coalesce(x.props ->> 'step', '') AS step, count(DISTINCT x.tenant_id) AS studios
        FROM product_events x JOIN tenants t ON t.id = x.tenant_id AND NOT t.is_demo
        WHERE x.name IN ('onboarding_step_done', 'onboarding_hidden', 'invite_created', 'invite_accepted') AND {PERIOD}
        GROUP BY 1, 2 ORDER BY 1, 2""",
}


def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "—"


def num(v):
    return "—" if v is None else (f"{v:.1f}" if isinstance(v, float) else str(v))


async def collect(dsn: str, d_from: date, d_to: date) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        out = {}
        for k, sql in Q.items():
            out[k] = [dict(r) for r in await conn.fetch(sql, d_from, d_to)]
        return out
    finally:
        await conn.close()


def report(m: dict, d_from: date, d_to: date) -> str:
    L = [f"Метрики экспериментов · {d_from} — {d_to - timedelta(days=1)} (демо-студия исключена)", ""]
    L.append("Э1. Разбор сообщения")
    if not m["e1_parse"]:
        L.append("  разборов за период нет")
    for r in m["e1_parse"]:
        L.append(f"  версия {r['version']}: разборов {r['parses']}, сохранено заказов {r['saved']} ({pct(r['saved'], r['parses'])})")
        L.append(f"    точность по полям «из чата» (основная): {pct(r['chat_kept'] or 0, r['chat_fields'] or 0)}"
                 f"  [{r['chat_kept'] or 0} из {r['chat_fields'] or 0}]")
        L.append(f"    заказов, где все поля «из чата» сохранены без правки: {pct(r['all_kept'], r['with_chat'])}")
        L.append(f"    медиана от разбора до сохранения: {num(r['median_sec'])} с")
    if m["e1_changed_fields"]:
        L.append("  чаще всего исправляют: " + ", ".join(f"{r['field']} — {r['n']}" for r in m["e1_changed_fields"]))
    f = m["e1_fixes"][0] if m["e1_fixes"] else {}
    L.append(f"  заказов создано: {f.get('orders', 0)}; исправляли в первые 24 ч время — {pct(f.get('time_fixed', 0), f.get('orders', 0))}, "
             f"адрес — {pct(f.get('addr_fixed', 0), f.get('orders', 0))}")
    L.append(f"  из них созданы через разбор: {f.get('from_chat', 0)}; исправляли время или адрес — {pct(f.get('from_chat_fixed', 0), f.get('from_chat', 0))}")
    L.append("")
    L.append("Э2. Завершение формы")
    if not m["e2_forms"]:
        L.append("  начатых форм за период нет")
    for r in m["e2_forms"]:
        L.append(f"  форма «{'новый заказ' if r['form'] == 'new' else 'правка'}»: начато {r['started']}, сохранено {r['completed']} — {pct(r['completed'], r['started'])} (основная)")
    for r in m["e2_events"]:
        L.append(f"  {r['name']}{' · ' + r['answer'] if r['answer'] else ''}: {r['n']}")
    L.append("")
    L.append("Первые шаги новой студии (PRD-6; до 27.12 — эксперимент Э3 с группами control/checklist, после — чек-лист у всех, группа «все»)")
    if not m["e3_activation"]:
        L.append("  регистраций за период нет")
    for r in m["e3_activation"]:
        L.append(f"  группа {r['grp']}: студий {r['studios']}, первый заказ за сутки {r['first_day']} — {pct(r['first_day'], r['studios'])}; прошло 7 дней {r['mature']}, активировано {r['activated']} — {pct(r['activated'], r['mature'])} (основная); "
                 f"медиана до первого заказа {num(r['median_hours_to_first_order'])} ч")
    for r in m["e3_steps"]:
        L.append(f"  {r['name']}{' · ' + r['step'] if r['step'] else ''}: студий {r['studios']}")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=os.environ.get("MIGRATE_DATABASE_URL", ""))
    ap.add_argument("--from", dest="d_from")
    ap.add_argument("--to", dest="d_to")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.dsn:
        sys.exit("Нужен адрес владельца БД: --dsn или MIGRATE_DATABASE_URL")
    dsn = a.dsn.replace("postgresql+asyncpg://", "postgresql://")
    # «сегодня» — по времени студии (как в приложении), а не по часам сервера: иначе ночью теряется текущий день
    today = datetime.now(timezone(timedelta(hours=int(os.environ.get("TZ_OFFSET_HOURS", "5"))))).date()
    d_to = date.fromisoformat(a.d_to) if a.d_to else today + timedelta(days=1)
    d_from = date.fromisoformat(a.d_from) if a.d_from else d_to - timedelta(days=a.days)
    m = asyncio.run(collect(dsn, d_from, d_to))
    print(json.dumps(m, ensure_ascii=False, default=str, indent=1) if a.json else report(m, d_from, d_to))


if __name__ == "__main__":
    main()
