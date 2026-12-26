"""Демо-студия с примерами: создаётся один раз и общая для всех тестировщиков."""
import asyncio
import random
import secrets
from datetime import date, datetime, timedelta, timezone

from . import repo
from .domain import rules
from .config import Settings
from .security import hash_password

DEMO_STUDIO = "Демо-студия «Лотос»"


async def _event(s, tid, oid, user, kind, text, day, hhmm, changes=None, rev=None):
    """Событие демо-истории. Для прошлых заказов — в день заказа, чтобы лента и журнал выглядели как настоящие."""
    if day >= (datetime.now(timezone.utc) + timedelta(hours=5)).date():
        return await repo.add_event(s, tid, oid, user, kind, text, changes, rev)
    await s.run(
        "INSERT INTO order_events (tenant_id, order_id, actor_id, actor_name, kind, rev, text, changes, at) "
        "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), CAST(:a AS uuid), :an, :k, CAST(:r AS text)::int, :x, CAST(:c AS text)::jsonb, "
        "CAST(:at AS text)::timestamptz)",
        {"t": tid, "o": oid, "a": user["id"], "an": user["name"], "k": kind, "r": rev, "x": text, "c": changes or [],
         "at": f"{(day - timedelta(days=1)).isoformat() if kind == 'created' else day.isoformat()} {hhmm}:00+05"})


async def _order(s, tid, mgr, flor, *, day, time, name, phone, addr, items, channel, price, pay="Оплачено", pack="", card="", comment="",
                 status="new", sent=False, acked=False, edits=None, paid=None, pay_method="Kaspi", recipient_name="", recipient_phone="",
                 delivery="delivery"):
    from .domain.rules import settle_payment, validate_order
    body = {"name": name, "phone": phone, "addr": addr, "due_date": day.isoformat(), "due_time": time, "items": items,
            "pack": pack, "card": card, "comment": comment, "channel": channel, "pay": pay, "price": price,
            "recipient_name": recipient_name, "recipient_phone": recipient_phone, "delivery": delivery,
            "pay_method": pay_method if pay != "Не оплачено" or paid else ""}
    if paid is not None:
        body["paid"] = paid
    clean, err = validate_order(body, day, allow_past=True)
    err.update(settle_payment(clean))
    assert not err, err
    cid = await repo.upsert_client(s, tid, clean["name"], clean["phone"])
    clean["recipient_id"] = await repo.upsert_recipient(s, tid, cid, clean.get("recipient_name", ""), clean.get("recipient_phone", ""))
    # поступление по заказу датируем днём приёма заказа, как и события (иначе вся история демо — «сегодня» в кассе)
    pay_at = min(datetime.combine(day - timedelta(days=1), datetime.min.time(), timezone(timedelta(hours=5))).replace(hour=18),
                 datetime.now(timezone.utc))
    await s.run("SELECT set_config('app.pay_at', :at, true), set_config('app.user_id', :u, true), set_config('app.user_name', :n, true)",
                {"at": pay_at.isoformat(), "u": mgr["id"], "n": mgr["name"]})
    oid = await repo.insert_order(s, tid, mgr, clean, cid)
    await s.run("SELECT set_config('app.pay_at', '', true)")
    await _event(s, tid, oid, mgr, "created", f"Заказ создан ({channel})", day, "18:00", rev=1)
    rev = 1
    for old_field, was, now in (edits or []):
        rev = await repo.update_order_fields(s, oid, {old_field: now}, None)
        label = {"due_time": "Время", "pack": "Упаковка"}[old_field]
        await _event(s, tid, oid, mgr, "edit", label, day, "08:30", changes=[{"field": old_field, "label": label, "was": was, "now": now}], rev=rev)
    if sent:
        await repo.set_order(s, oid, status="assembling", sent_rev=rev)
        await _event(s, tid, oid, mgr, "send", "Отправлен флористу", day, "09:00", rev=rev)
        if acked:
            await repo.set_order(s, oid, ack_rev=rev)
            await _event(s, tid, oid, flor, "ack", "Флорист прочитал", day, "09:05", rev=rev)
    if status in ("ready", "delivery", "done"):
        await repo.set_order(s, oid, status=status)
        await _event(s, tid, oid, flor, "complete", "Букет собран (проверка 3 из 3)", day, "11:00", rev=rev)
    return oid


async def _seed_dates(s, tid: str, today: date):
    """Важные даты демо-клиентов: часть попадает в «Скоро праздники» на ближайшие дни."""
    for phone, rphone, title, shift, year in [("+77000000001", "+77000000011", "День рождения мамы", 4, 1968),
                                               ("+77000000008", "+77000000012", "Годовщина свадьбы", 2, 2015),
                                               ("+77000000003", None, "День рождения", 10, 1994),
                                               ("+77000000004", None, "День рождения", 120, None)]:
        cl = await s.one("SELECT id FROM clients WHERE phone = CAST(:p AS text)", {"p": phone})
        rec = await s.one("SELECT id FROM recipients WHERE client_id = CAST(:c AS uuid) AND phone = CAST(:p AS text)", {"c": cl["id"], "p": rphone}) if rphone else None
        d = today + timedelta(days=shift)
        await repo.add_date(s, tid, cl["id"], {"title": title, "month": d.month, "day": d.day, "year": year, "recipient_id": rec and rec["id"]})


async def _seed_loyalty(s, tid: str, mgr: dict):
    """Демо бонусов: 5 % кэшбэк, до 30 % заказа бонусами; у Алии бонусы за выполненный заказ, у Нурлана — личная скидка и подарок."""
    await repo.set_loyalty(s, tid, "5", 30)
    for o in await s.fetch("SELECT id, number, client_id, price, paid FROM orders WHERE status = 'done' ORDER BY number"):
        amount = rules.bonus_accrual(o["price"], o["paid"], 5)
        if amount:
            await repo.add_bonus(s, tid, mgr, o["client_id"], amount, "accrue", f"За заказ №{o['number']}", o["id"])
            await s.run("UPDATE orders SET bonus_accrued = CAST(:b AS text)::int WHERE id = CAST(:i AS uuid)", {"b": amount, "i": o["id"]})
    n = await s.one("SELECT id FROM clients WHERE phone = '+77000000008'")
    await repo.set_discount(s, n["id"], 10)
    await repo.add_bonus(s, tid, mgr, n["id"], 2000, "manual", "Подарок к годовщине свадьбы")


async def seed_demo(s, tid: str, mgr: dict, flor: dict, today: date):
    y, tm = today - timedelta(days=1), today + timedelta(days=1)
    await _order(s, tid, mgr, flor, day=y, time="12:00", name="Алия К.", phone="+77000000001", addr="ул. Абая 12, кв. 12", items="Розы красные, 15 шт.",
                 channel="Instagram", price=24000, pack="Белая", card="С днём рождения!", status="done", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="15:00", name="Алия К.", phone="+77000000001", addr="ул. Абая 12, кв. 12", items="Розы красные, 15 шт.",
                 channel="Instagram", price=24000, pack="Крафт", card="С днём рождения, мама!", comment="Позвонить за 10 минут",
                 recipient_name="Гульнара (мама)", recipient_phone="+77000000011", status="assembling", sent=True, acked=True)
    await _order(s, tid, mgr, flor, day=today, time="16:30", name="Данияр С.", phone="+77000000002", addr="", items="Тюльпаны, 25 шт.",
                 channel="WhatsApp", price=15000, pay="Не оплачено", delivery="pickup", comment="Заберёт сам после работы")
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
                 channel="Телефон", price=36000, paid=10000, card="Любимой жене",
                 recipient_name="Жанар М.", recipient_phone="+77000000012")
    await _seed_dates(s, tid, today)
    await _seed_loyalty(s, tid, mgr)
    for name, unit, qty, mn, price in [("Розы красные", "шт", 40, 20, 900), ("Розы белые", "шт", 12, 15, 1000), ("Пионы", "шт", 18, 10, 2500),
                                       ("Тюльпаны", "шт", 60, 30, 600), ("Хризантемы", "шт", 25, 15, 700), ("Герберы", "шт", 8, 10, 800),
                                       ("Гвоздики", "шт", 50, 20, 450), ("Эвкалипт", "ветка", 20, 5, 500), ("Бумага крафт", "м", 30, 10, 500),
                                       ("Лента атласная", "рул", 14, 5, 300)]:
        await repo.add_stock_item(s, tid, name, unit, qty, mn, price, "material" if unit in ("м", "рул") else "flower", aliases=STOCK_ALIASES.get(name, ""))
    for name, price in [("Оформление", 1500), ("Сборка в шляпную коробку", 3000), ("Доставка за город", 3000)]:  # справочник услуг (PRD-3)
        await repo.add_service(s, tid, name, price)


# другие названия — по ним тоже находится цветок в заказе (отзыв флориста 26.12)
STOCK_ALIASES = {"Розы красные": "rose, роза", "Розы белые": "rose, роза", "Пионы": "peony, пион", "Тюльпаны": "tulip, тюльпан",
                 "Хризантемы": "кустовая хризантема, chrysanthemum", "Герберы": "gerbera", "Гвоздики": "диантус, dianthus, carnation",
                 "Эвкалипт": "eucalyptus"}


DEMO_CLIENTS = [("Асель Ж.", "+77020000101"), ("Тимур О.", "+77020000102"), ("Жанна П.", "+77020000103"), ("Олжас Е.", "+77020000104"),
                ("Гульнара С.", "+77020000105"), ("Арман К.", "+77020000106"), ("Дана М.", "+77020000107"), ("Руслан Б.", "+77020000108"),
                ("Сауле Н.", "+77020000109"), ("Марат Т.", "+77020000110"), ("Индира А.", "+77020000111"), ("Бекзат Ш.", "+77020000112")]
DEMO_ITEMS = [("Розы красные, 15 шт.", 24000), ("Пионы, 9 шт.", 27000), ("Тюльпаны, 25 шт.", 15000), ("Хризантемы, 11 шт.", 12000),
              ("Букет «Нежность»", 19000), ("Композиция в коробке", 32000), ("Розы белые, 21 шт.", 36000), ("Эустомы, 7 шт.", 14500)]


async def seed_finance(s, tid: str, director: dict, mgr: dict, flor: dict, today: date):
    """Финансовая история демо-студии: прошлые заказы, расходы, аренда, зарплата."""
    from . import repo_fin
    from .domain import finance as fin
    rnd = random.Random(727)
    channels = ["Instagram", "Instagram", "WhatsApp", "WhatsApp", "Kaspi", "Telegram", "Flowwow", "Магазин"]
    # выполненные заказы за ~2,5 прошлых месяца (выручка для отчётов)
    for back in range(75, 1, -1):
        day = today - timedelta(days=back)
        for _ in range(rnd.choice([2, 3, 3, 4, 4, 5])):
            name, phone = rnd.choice(DEMO_CLIENTS)
            items, price = rnd.choice(DEMO_ITEMS)
            pay = "Не оплачено" if back < 12 and rnd.random() < 0.06 else "Оплачено"
            await _order(s, tid, mgr, flor, day=day, time=f"{rnd.randint(10, 19)}:{rnd.choice(['00', '30'])}", name=name, phone=phone,
                         addr=f"ул. Абая {rnd.randint(1, 150)}", items=items, channel=rnd.choice(channels), price=price + rnd.choice([0, 0, 1500, 3000]),
                         pay=pay, status="done", sent=True, acked=True)

    async def entry(kind, cat, amount, day, acc="Наличные", note="", **kw):
        if day <= today:
            await repo_fin.add_entry(s, tid, director, kind=kind, category=cat, amount=amount, day=day.isoformat(), account=acc, note=note, **kw)

    cur = today.replace(day=1)
    months = [fin.add_months(cur, -2), fin.add_months(cur, -1), cur]
    for m in months:
        for wk in (2, 9, 16, 23):
            await entry("expense", "Закуп цветов", rnd.randrange(130, 210) * 1000, m.replace(day=wk), "Kaspi", "Поставщик «Цветы Алматы»")
        await entry("expense", "Упаковка и материалы", rnd.randrange(18, 35) * 1000, m.replace(day=6), "Kaspi", "Бумага, ленты, коробки")
        await entry("expense", "Реклама и маркетинг", 40000, m.replace(day=3), "Kaspi", "Таргет в Instagram")
        await entry("expense", "Доставка и такси", rnd.randrange(25, 45) * 1000, m.replace(day=20), "Наличные", "Такси для доставок")
        await entry("expense", "Комиссии и эквайринг", rnd.randrange(8, 16) * 1000, m.replace(day=27), "Расчётный счёт", "Комиссия Kaspi QR и Flowwow")
    await entry("income", "Возврат от поставщика", 15000, months[1].replace(day=12), "Kaspi", "Возврат за увядшую партию")
    await entry("expense", "Изъятие владельцем", 200000, months[1].replace(day=28), "Расчётный счёт", "Дивиденды владельцу")
    # постоянные платежи; прошлые месяцы уже проведены, текущий — ждёт проведения
    for name, cat, amount, pay_day, acc in [("Аренда помещения", "Аренда", 350000, 5, "Расчётный счёт"),
                                            ("Коммунальные услуги", "Коммунальные услуги", 38000, 10, "Расчётный счёт"),
                                            ("Интернет и связь", "Связь и интернет", 12000, 15, "Kaspi"),
                                            ("Обслуживание счёта", "Банк и обслуживание", 9000, 1, "Расчётный счёт")]:
        r = await repo_fin.add_recurring(s, tid, {"name": name, "category": cat, "amount": amount, "pay_day": pay_day, "account": acc})
        for m in months[:2]:
            await entry("expense", cat, amount, m.replace(day=pay_day), acc, f"{name} за {fin.period_label('month', m).lower()}",
                        source="recurring", ref_id=r["id"], ref_month=m.isoformat())
    # сотрудники и зарплата за прошлые месяцы (выплачена)
    staff = []
    for f in [{"user_id": mgr["id"], "name": mgr["name"].split(" (")[0], "position": "Менеджер", "salary": 220000, "percent": 2, "percent_base": "own"},
              {"user_id": flor["id"], "name": flor["name"].split(" (")[0], "position": "Флорист", "salary": 180000, "percent": 5, "percent_base": "own"},
              {"name": "Ерлан", "position": "Курьер", "salary": 120000}]:
        row = await repo_fin.add_staff(s, tid, f)
        staff.append(await repo_fin.get_staff(s, row["id"]))
    st = fin.merge_settings({})
    for m in months[:2]:
        a, b = m.isoformat(), fin.month_end(m).isoformat()
        for x in staff:
            base_rev = await repo_fin.own_revenue(s, x["user_id"], a, b) if x["user_id"] else 0
            bonus = fin.bonus_amount(x["percent"], base_rev)
            calc = {**fin.calc_payroll(x["salary"], bonus, 0, 0, st), "base": x["salary"], "bonus": bonus}
            p = await repo_fin.upsert_payroll(s, tid, a, x, calc, 0, 0, "")
            payday = fin.add_months(m, 1).replace(day=5)
            if payday <= today:
                lbl = fin.period_label("month", m).lower()
                await entry("expense", "Зарплата", calc["net"], payday, "Расчётный счёт", f"{x['name']}: зарплата за {lbl}", source="payroll", ref_id=p["id"], ref_month=a)
                await entry("expense", "Налоги и взносы с ФОТ", calc["withheld"] + calc["employer"], payday, "Расчётный счёт",
                            f"{x['name']}: ИПН, ОПВ, ВОСМС, СО, ООСМС, ОПВР за {lbl}", source="payroll", ref_id=p["id"], ref_month=a)
                await repo_fin.set_payroll_paid(s, p["id"])


async def ensure_director(s, tid: str, today: date):
    """Добавляет директора и финансовые данные в демо-студию (в том числе созданную до появления финансов)."""
    await s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": tid})
    if await s.one("SELECT id FROM users WHERE role = 'director' LIMIT 1"):
        return
    users = {u["role"]: u for u in await s.fetch("SELECT id, name, role FROM users WHERE active ORDER BY created_at")}
    pw = await asyncio.to_thread(hash_password, secrets.token_urlsafe(24))
    d = await repo.add_user(s, tid, "demo.director@example.kz", "Ержан (директор)", "director", pw)
    await seed_finance(s, tid, d, users["manager"], users["florist"], today)


async def ensure_demo(s, settings: Settings, today: date) -> str:
    """Создаёт демо-студию, если её нет. Безопасно при параллельных вызовах (advisory lock)."""
    await s.run("SELECT pg_advisory_xact_lock(727001)")
    # демо-студия живёт один день: первый вход после полуночи начинает с чистых данных
    await s.one("SELECT reset_demo_if_stale(CAST(:h AS text)::int) AS reset", {"h": settings.tz_offset_hours})
    row = await s.one("SELECT demo_tenant_id() AS t")
    if row and row["t"]:
        await ensure_director(s, row["t"], today)
        return row["t"]
    pw = await asyncio.to_thread(hash_password, secrets.token_urlsafe(24))  # входа по паролю у демо-аккаунтов нет, только кнопка
    r = await repo.register_studio(s, DEMO_STUDIO, "demo.manager@example.kz", "Айгерим (менеджер)", pw, True, role="manager")
    tid = r["tenant_id"]
    await s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": tid})
    mgr = {"id": r["user_id"], "name": "Айгерим (менеджер)"}
    f = await repo.add_user(s, tid, "demo.florist@example.kz", "Мадина (флорист)", "florist", pw)
    await seed_demo(s, tid, mgr, {"id": f["id"], "name": "Мадина (флорист)"}, today)
    await ensure_director(s, tid, today)
    # демо-история уже «прочитана»: в уведомлениях новым будет только то, что сделают тестировщики
    await s.run("UPDATE users SET notif_seen_at = now()")
    # касса демо: за прошлые дни чеки выбиты, сегодняшние ещё нужно отметить
    await s.run("UPDATE payments SET receipt = 'выбит', receipt_at = at WHERE amount > 0 AND at < date_trunc('day', now() AT TIME ZONE '+05') AT TIME ZONE '+05'")
    return tid
