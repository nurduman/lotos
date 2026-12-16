"""Демо-студия с примерами: создаётся один раз и общая для всех тестировщиков."""
import asyncio
import secrets
from datetime import date, timedelta

from . import repo
from .config import Settings
from .security import hash_password

DEMO_STUDIO = "Демо-студия «Лотос»"


async def _order(s, tid, mgr, flor, *, day, time, name, phone, addr, items, channel, price, pay="Оплачено", pack="", card="", comment="",
                 status="new", sent=False, acked=False, edits=None):
    from .domain.rules import validate_order
    clean, err = validate_order({"name": name, "phone": phone, "addr": addr, "due_date": day.isoformat(), "due_time": time, "items": items,
                                 "pack": pack, "card": card, "comment": comment, "channel": channel, "pay": pay, "price": price},
                                day, allow_past=True)
    assert not err, err
    cid = await repo.upsert_client(s, tid, clean["name"], clean["phone"])
    oid = await repo.insert_order(s, tid, mgr, clean, cid)
    await repo.add_event(s, tid, oid, mgr, "created", f"Заказ создан ({channel})", rev=1)
    rev = 1
    for old_field, was, now in (edits or []):
        rev = await repo.update_order_fields(s, oid, {old_field: now}, None)
        label = {"due_time": "Время", "pack": "Упаковка"}[old_field]
        await repo.add_event(s, tid, oid, mgr, "edit", label, changes=[{"field": old_field, "label": label, "was": was, "now": now}], rev=rev)
    if sent:
        await repo.set_order(s, oid, status="assembling", sent_rev=rev)
        await repo.add_event(s, tid, oid, mgr, "send", "Отправлен флористу", rev=rev)
        if acked:
            await repo.set_order(s, oid, ack_rev=rev)
            await repo.add_event(s, tid, oid, flor, "ack", "Флорист прочитал", rev=rev)
    if status in ("ready", "delivery", "done"):
        await repo.set_order(s, oid, status=status)
        await repo.add_event(s, tid, oid, flor, "complete", "Букет собран (проверка 4 из 4)", rev=rev)
    return oid


async def seed_demo(s, tid: str, mgr: dict, flor: dict, today: date):
    y, tm = today - timedelta(days=1), today + timedelta(days=1)
    await _order(s, tid, mgr, flor, day=y, time="12:00", name="Алия К.", phone="+77000000001", addr="ул. Абая 12, кв. 12", items="Розы красные, 15 шт.",
                 channel="Instagram", price=24000, pack="Белая", card="С днём рождения!", status="done", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="15:00", name="Алия К.", phone="+77000000001", addr="ул. Абая 12, кв. 12", items="Розы красные, 15 шт.",
                 channel="Instagram", price=24000, pack="Крафт", card="С днём рождения, мама!", comment="Позвонить за 10 минут",
                 status="assembling", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="16:30", name="Данияр С.", phone="+77000000002", addr="мкр. Самал-2, 15", items="Тюльпаны, 25 шт.",
                 channel="WhatsApp", price=15000, pay="Не оплачено")
    await _order(s, tid, mgr, flor, day=today, time="18:00", name="Мадина Т.", phone="+77000000003", addr="пр. Республики 5", items="Пионы, 9 шт.",
                 channel="Telegram", price=27000, pack="Белая")
    await _order(s, tid, mgr, flor, day=today, time="14:00", name="Ербол А.", phone="+77000000004", addr="ул. Кенесары 7", items="Букет «Нежность»",
                 channel="WhatsApp", price=19000, status="assembling", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="14:30", name="Светлана Н.", phone="+77000000005", addr="ул. Сейфуллина 21", items="Пионы, 9 шт.",
                 channel="Kaspi", price=27000, status="ready", sent=True, acked=True, edits=[("due_time", "14:00", "14:30")])
    await _order(s, tid, mgr, flor, day=today, time="13:00", name="Айгерим Б.", phone="+77000000006", addr="ул. Тауелсиздик 3", items="Композиция в коробке",
                 channel="Flowwow", price=32000, status="delivery", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="11:00", name="Камила Р.", phone="+77000000007", addr="ул. Богенбай батыра 9", items="Хризантемы, 11 шт.",
                 channel="WhatsApp", price=12000, status="done", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=tm, time="10:00", name="Нурлан М.", phone="+77000000008", addr="пр. Туран 37", items="Розы белые, 21 шт.",
                 channel="Телефон", price=36000, pay="Предоплата", card="Любимой жене")
    for name, unit, qty, mn in [("Розы красные", "шт", 40, 20), ("Розы белые", "шт", 12, 15), ("Пионы", "шт", 18, 10), ("Тюльпаны", "шт", 60, 30),
                                ("Хризантемы", "шт", 25, 15), ("Герберы", "шт", 8, 10), ("Бумага крафт", "м", 30, 10), ("Лента атласная", "рул", 14, 5)]:
        await repo.add_stock_item(s, tid, name, unit, qty, mn)


async def ensure_demo(s, settings: Settings, today: date) -> str:
    """Создаёт демо-студию, если её нет. Безопасно при параллельных вызовах (advisory lock)."""
    await s.run("SELECT pg_advisory_xact_lock(727001)")
    row = await s.one("SELECT demo_tenant_id() AS t")
    if row and row["t"]:
        return row["t"]
    pw = await asyncio.to_thread(hash_password, secrets.token_urlsafe(24))  # входа по паролю у демо-аккаунтов нет, только кнопка
    r = await repo.register_studio(s, DEMO_STUDIO, "demo.manager@example.kz", "Айгерим (менеджер)", pw, True)
    tid = r["tenant_id"]
    await s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": tid})
    mgr = {"id": r["user_id"], "name": "Айгерим (менеджер)"}
    f = await repo.add_user(s, tid, "demo.florist@example.kz", "Мадина (флорист)", "florist", pw)
    await seed_demo(s, tid, mgr, {"id": f["id"], "name": "Мадина (флорист)"}, today)
    return tid
