"""Обработчики API. Не зависят от веб-фреймворка: получают Ctx, возвращают dict/list или (status, dict)."""
import asyncio
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import limits, repo
from .config import Settings
from .domain import experiments, rules
from .errors import ApiError, Conflict
from .security import DUMMY_HASH, hash_password, make_token, verify_password


@dataclass
class Ctx:
    s: object
    settings: Settings
    user: dict | None = None
    params: dict = field(default_factory=dict)
    query: dict = field(default_factory=dict)
    body: dict = field(default_factory=dict)
    ip: str = ""
    db: object = None
    # вызываются после отката, если обработчик завершился ошибкой ApiError (например, записать неудачный вход)
    on_error: list = field(default_factory=list)

    @property
    def now(self) -> datetime:
        return datetime.now(timezone(timedelta(hours=self.settings.tz_offset_hours)))

    @property
    def today(self) -> date:
        return self.now.date()

    @property
    def tid(self) -> str:
        return self.user["tenant_id"]


@dataclass
class Route:
    method: str
    path: str
    fn: object
    roles: tuple | None
    auth: bool
    raw: int = 0  # >0: тело — двоичные данные (фото) не больше raw байт, в c.body["_raw"]


ROUTES: list[Route] = []


def route(method, path, roles=None, auth=True, raw=0):
    def deco(fn):
        ROUTES.append(Route(method, path, fn, roles, auth, raw))
        return fn
    return deco


MANAGER = ("manager", "director")  # директор может всё, что менеджер
DIRECTOR = ("director",)
ANY = ("manager", "florist", "director")


def need(body: dict, *keys):
    missing = {k: "Обязательное поле" for k in keys if body.get(k) in (None, "")}
    if missing:
        raise ApiError(422, "validation", "Заполните обязательные поля", missing)


def uuid_ok(v: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", v or ""):
        raise ApiError(404, "not_found", "Не найдено")
    return v


# ---------------- представление заказа ----------------
def order_view(o: dict, role: str) -> dict:
    o = dict(o)
    o["status_ru"] = rules.STATUS_RU[o["status"]]
    in_work = o["status"] in ("assembling", "ready")
    o["unread"] = o["status"] == "assembling" and o["sent_rev"] > 0 and o["ack_rev"] < o["sent_rev"]
    # «флорист не знает об изменениях» — только если менялось то, что важно для сборки (не телефон и не оплата)
    o["unsent"] = o["sent_rev"] > 0 and o.pop("florist_unsent", 0) > 0 and in_work
    o["changed"] = o["edits"] > 0
    o["checks"] = rules.florist_checks(o)
    if role == "florist":
        # флористу не нужны деньги и контакты; адрес и получатель — только как «доставка/самовывоз» и имя для открытки
        for k in ("phone", "addr", "addr_parts", "price", "pay", "paid", "pay_method", "recipient_phone", "channel", "client_id", "recipient_id", "created_at",
                  "bonus_used", "bonus_accrued", "pack_price"):
            o.pop(k, None)
        o["lines"] = [{k: x.get(k) for k in ("name", "unit", "qty")} for x in o.get("lines") or []]
        o["svc"] = [{k: x.get(k) for k in ("name", "qty")} for x in o.get("svc") or []]
    else:
        o["lines_total"] = rules.lines_total(o.get("lines"))
        o["svc_total"] = rules.svc_total(o.get("svc"))
        o["calc_price"] = rules.calc_price(o.get("lines"), o.get("pack_price"), o.get("svc"))
        # цена продажи (до оплаты бонусами) против расчётной (цветы + упаковка): наценка или скидка
        o["price_vs_lines"] = rules.price_vs_lines((o.get("price") or 0) + (o.get("bonus_used") or 0), o["calc_price"])
    return o


def events_view(events: list[dict], role: str) -> list[dict]:
    if role != "florist":
        return events
    out = []
    for e in events:
        if e["kind"] == "edit":
            ch = [c for c in e["changes"] if c["field"] in rules.FLORIST_FIELDS]
            if not ch:
                continue
            out.append({**e, "changes": ch})
        elif e["kind"] in ("send", "ack", "complete", "question", "answer"):
            out.append(e)
    return out


def split_changes(events: list[dict], o: dict) -> tuple[list, list]:
    """(не прочитанные флористом изменения, не отправленные флористу изменения)."""
    unread, unsent = [], []
    for e in events:
        if e["kind"] != "edit" or e["rev"] is None:
            continue
        if o["sent_rev"] and e["rev"] > o["sent_rev"]:
            unsent.append(e)
        elif o["sent_rev"] and o["ack_rev"] < e["rev"] <= o["sent_rev"]:
            unread.append(e)
    return unread, unsent


# ---------------- служебное ----------------
@route("GET", "/api/health", auth=False)
async def health(c: Ctx):
    row = await c.s.one("SELECT 1 AS ok")
    return {"ok": bool(row), "time": c.now.isoformat(timespec="seconds")}


@route("GET", "/api/config", auth=False)
async def config(c: Ctx):
    return {"demo": c.settings.demo_mode, "channels": rules.CHANNELS, "pays": rules.PAYS, "pay_methods": rules.PAY_METHODS,
            "delivery": rules.DELIVERY, "statuses": rules.STATUS_RU,
            "today": c.today.isoformat(), "photos": bool(c.settings.photo_dir), "pack_tiers": rules.PACK_TIERS}


# ---------------- вход ----------------
_attempts: dict[str, list[float]] = {}


def _throttle(key: str, limit=10, window=300, msg="Слишком много попыток входа. Подождите несколько минут."):
    now = time.time()
    hits = [t for t in _attempts.get(key, []) if now - t < window]
    if len(hits) >= limit:
        raise ApiError(429, "too_many", msg)
    hits.append(now)
    _attempts[key] = hits
    if len(_attempts) > 5000:
        _attempts.clear()


def tenant_view(t: dict) -> dict:
    return {"name": t["name"], "is_demo": t["is_demo"], "features": experiments.features(t["id"], t.get("features")),
            "channels": t.get("channels") or rules.CHANNELS, "channel_suggest": rules.CHANNEL_SUGGEST,
            "city": t.get("city") or "Алматы", "cities": list(rules.CITIES),
            "first_steps": not t["is_demo"] and not t.get("first_steps_hidden", True)}


def user_view(u: dict) -> dict:
    """Пользователь для экрана: основная роль и все роли (менеджер может ещё и собирать букеты)."""
    roles = [u["role"]] + (["florist"] if u.get("also_florist") and u["role"] != "florist" else [])
    return {"id": u["id"], "name": u["name"], "role": u["role"], "roles": roles, "email": u["email"]}


async def _login_result(c: Ctx, u: dict, t: dict):
    full = await repo.current_user(c.s, u["id"]) or u  # после set_config студии: видна отметка «ещё и флорист»
    token = make_token(c.settings.jwt_secret, u["id"], u["tenant_id"], c.settings.token_ttl_hours, demo=bool(t and t.get("is_demo")),
                       pw_ver=full.get("pw_ver") or 0)
    return {"token": token, "user": user_view({**u, "also_florist": full.get("also_florist", False)}), "tenant": tenant_view(t)}


async def studio_channels(c: Ctx) -> list[str]:
    t = await repo.tenant_info(c.s, c.tid)
    return (t and t.get("channels")) or rules.CHANNELS


@route("POST", "/api/auth/login", auth=False)
async def login(c: Ctx):
    need(c.body, "email", "password")
    email = str(c.body["email"]).strip().lower()[:200]
    keys = limits.login_keys(c.settings.jwt_secret, c.ip, email)
    await limits.check(c.s, keys, limits.LOGIN_RULES, limits.TOO_MANY_LOGIN)
    u = await repo.auth_by_email(c.s, email)
    # для неизвестной почты тоже считаем scrypt: по времени ответа нельзя узнать, есть ли такая почта
    pw_ok = await asyncio.to_thread(verify_password, str(c.body["password"]), u["pw_hash"] if u else DUMMY_HASH)
    if not (u and u["active"] and pw_ok):
        c.on_error.append(lambda: limits.record(c.db, keys.values()))
        raise ApiError(401, "bad_credentials", "Неверная почта или пароль")
    await limits.clear(c.s, [keys["ip_email"]])
    await c.s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": u["tenant_id"]})
    t = await repo.tenant_info(c.s, u["tenant_id"])
    return await _login_result(c, u, t)


@route("POST", "/api/auth/demo", auth=False)
async def demo_login(c: Ctx):
    if not c.settings.demo_mode:
        raise ApiError(403, "demo_off", "Демо-вход отключён")
    role = c.body.get("role")
    if role not in ("manager", "florist", "director"):
        raise ApiError(422, "validation", "Выберите роль", {"role": "manager, florist или director"})
    from .seed import ensure_demo
    await ensure_demo(c.s, c.settings, c.today)
    u = await repo.auth_demo(c.s, role)
    if not u:
        raise ApiError(503, "demo_missing", "Демо-данные не готовы, попробуйте ещё раз")
    await c.s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": u["tenant_id"]})
    t = await repo.tenant_info(c.s, u["tenant_id"])
    return await _login_result(c, u, t)


@route("POST", "/api/auth/register", auth=False)
async def register(c: Ctx):
    need(c.body, "studio", "name", "email", "password")
    studio, name = str(c.body["studio"]).strip(), str(c.body["name"]).strip()
    email, pw = str(c.body["email"]).strip().lower(), str(c.body["password"])
    errs = {}
    if not (1 <= len(studio) <= 120):
        errs["studio"] = "Название студии от 1 до 120 символов"
    if not (1 <= len(name) <= 80):
        errs["name"] = "Имя от 1 до 80 символов"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
        errs["email"] = "Введите почту, например name@mail.kz"
    if len(pw) < 8:
        errs["password"] = "Пароль — минимум 8 символов"
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    reg = {"reg_ip": limits.key(c.settings.jwt_secret, "reg_ip", c.ip)}
    await limits.check(c.s, reg, limits.REGISTER_RULES, limits.TOO_MANY_REGISTER)
    await c.s.run("INSERT INTO auth_attempts (key) VALUES (CAST(:k AS text))", {"k": reg["reg_ip"]})  # успех: в этой же транзакции
    c.on_error.append(lambda: limits.record(c.db, reg.values()))  # ошибка: после отката
    if await repo.auth_by_email(c.s, email):
        raise ApiError(409, "email_taken", "Эта почта уже зарегистрирована", {"email": "Эта почта уже зарегистрирована"})
    h = await asyncio.to_thread(hash_password, pw)
    r = await repo.register_studio(c.s, studio, email, name, h)
    u = {"id": r["user_id"], "tenant_id": r["tenant_id"], "name": name, "role": "director", "email": email}
    await c.s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": u["tenant_id"]})
    t = await repo.tenant_info(c.s, u["tenant_id"])
    feats = experiments.features(t["id"], t["features"])
    await repo.track(c.s, t["id"], u["id"], "studio_registered", {e: feats[e] for e in experiments.EXPERIMENTS})
    return 201, await _login_result(c, u, t)


@route("GET", "/api/me", roles=ANY)
async def me(c: Ctx):
    t = await repo.tenant_info(c.s, c.tid)
    return {"user": user_view(c.user), "tenant": tenant_view(t)}


@route("POST", "/api/track", roles=ANY)
async def track(c: Ctx):
    """Продуктовое событие из интерфейса. Только имена и свойства из белого списка, без данных заказов."""
    _throttle(f"track|{c.user['id']}", limit=300, window=3600, msg="Слишком много событий")
    try:
        props = experiments.clean_event(c.body.get("name"), c.body.get("props"))
    except experiments.BadEvent as e:
        raise ApiError(422, "validation", "Неизвестное событие", {"event": str(e)})
    await repo.track(c.s, c.tid, c.user["id"], c.body["name"], props)
    return {"ok": True}


# ---------------- заказы ----------------
@route("GET", "/api/orders", roles=ANY)
async def orders_list(c: Ctx):
    q = c.query
    d = q.get("date", "today")
    today = c.today
    date_val, overdue = None, False
    if d == "today":
        date_val, overdue = today.isoformat(), True
    elif d == "tomorrow":
        date_val = (today + timedelta(days=1)).isoformat()
    elif d == "after":  # послезавтра
        date_val = (today + timedelta(days=2)).isoformat()
    elif d != "all":
        if not rules.parse_date(d):
            raise ApiError(422, "validation", "Неверная дата", {"date": "Формат ГГГГ-ММ-ДД"})
        date_val = d
    channel = q.get("channel") or None
    if channel and channel not in await studio_channels(c):
        raise ApiError(422, "validation", "Неизвестный канал", {"channel": "?"})
    rows = await repo.list_orders(c.s, date=date_val, overdue_before=overdue, q=(q.get("q") or "").strip()[:100] or None,
                                  channel=channel, status=q.get("status") or None, changed=q.get("changed") == "1",
                                  florist=c.user["role"] == "florist" or (q.get("queue") == "1" and "florist" in c.user["roles"]),
                                  branch=branch_scope(c, q.get("branch")))
    out = []
    for o in rows:
        v = order_view(o, c.user["role"])
        v["overdue"] = o["due_date"] < today.isoformat() and o["status"] in rules.OPEN_STATUSES
        out.append(v)
    return {"orders": out, "today": today.isoformat()}


@route("POST", "/api/orders/parse", roles=MANAGER)
async def orders_parse(c: Ctx):
    text = str(c.body.get("message") or "")[:3000]
    if not text.strip():
        raise ApiError(422, "validation", "Вставьте сообщение клиента", {"message": "Пусто"})
    res = rules.parse_message(text, c.today)
    t = await repo.tenant_info(c.s, c.tid)
    version = "v2" if experiments.features(c.tid, t["features"])["parse_v2"] else "v1"
    client = str(c.body.get("client") or "").strip()[:120]
    if client:
        res["fields"].setdefault("name", client)
        res["tags"].setdefault("name", "chat")
        res["missing"] = [k for k in res["missing"] if k != "name"]
    # знакомый клиент по телефону — подставим имя и подскажем историю
    ph = res["fields"].get("phone")
    if ph:
        found = await repo.list_clients(c.s, ph)
        if found:
            res["known_client"] = {"id": found[0]["id"], "name": found[0]["name"]}
            if "name" not in res["fields"]:
                res["fields"]["name"], res["tags"]["name"] = found[0]["name"], "check"
                res["missing"] = [k for k in res["missing"] if k != "name"]
    # для Э1: что нашёл разбор (названия полей и метки, значения — только как HMAC до сохранения заказа)
    res["parse_id"] = await repo.parse_log_add(c.s, c.tid, c.user["id"], version, res["tags"], res["missing"],
                                               experiments.digests(c.settings.jwt_secret, res["fields"]))
    return res


@route("POST", "/api/orders/check-duplicates", roles=MANAGER)
async def orders_dups(c: Ctx):
    clean, _ = rules.validate_order(c.body, c.today, require_all=False, allow_past=True)
    if "due_date" not in clean:
        return {"duplicates": []}
    cur = await repo.open_orders_on(c.s, clean["due_date"])
    skip = c.body.get("exclude_id")
    dups = rules.find_duplicates({**c.body, **clean}, [o for o in cur if o["id"] != skip])
    return {"duplicates": [{"id": o["id"], "number": o["number"], "name": o["name"], "due_time": o["due_time"], "addr": o["addr"]} for o in dups]}


async def _resolve_lines(c: Ctx, clean: dict, errors: dict, branch=None) -> None:
    """Подставляет в строки состава название, единицу и цену со склада студии. Чужие и удалённые позиции — ошибка."""
    if "lines" not in clean or "lines" in errors:
        return
    stock = {r["id"]: r for r in await repo.stock_by_ids(c.s, [x["item_id"] for x in clean["lines"]])}
    out = []
    for x in clean["lines"]:
        it = stock.get(x["item_id"])
        if not it:
            errors["lines"] = "Позиции нет на складе — выберите из списка"
            return
        if branch is not None and it["branch_id"] and it["branch_id"] != branch:
            errors["lines"] = f"«{it['name']}» — со склада другой точки. Выберите позицию склада этой точки"
            return
        out.append({"item_id": it["id"], "name": it["name"], "unit": it["unit"], "qty": x["qty"], "price": it["price"], "kind": it["kind"]})
    clean["lines"] = out


async def _resolve_svc(c: Ctx, clean: dict, errors: dict, old=None) -> None:
    """Подставляет в услуги заказа название и цену из справочника студии. Цена фиксируется при сохранении: услуга,
    уже бывшая в заказе, сохраняет прежнюю цену, даже если справочник изменили или услугу выключили."""
    if "svc" not in clean or "svc" in errors:
        return
    kept = {x["service_id"]: x for x in (old or [])}
    found = {r["id"]: r for r in await repo.services_by_ids(c.s, [x["service_id"] for x in clean["svc"] if x["service_id"] not in kept])}
    out = []
    for x in clean["svc"]:
        if x["service_id"] in kept:
            k = kept[x["service_id"]]
            out.append({"service_id": k["service_id"], "name": k["name"], "qty": x["qty"], "price": k["price"]})
            continue
        sv = found.get(x["service_id"])
        if not sv or not sv["active"]:
            errors["svc"] = "Такой услуги нет в справочнике — выберите из списка"
            return
        out.append({"service_id": sv["id"], "name": sv["name"], "qty": x["qty"], "price": sv["price"]})
    clean["svc"] = out


async def _send(c: Ctx, o: dict, text: str):
    """Фиксирует, что флорист должен увидеть актуальную версию заказа o."""
    new_status = "assembling" if o["status"] in ("new", "ready") else o["status"]
    await repo.set_order(c.s, o["id"], status=new_status, sent_rev=o["rev"])
    await repo.add_event(c.s, c.tid, o["id"], c.user, "send", text, rev=o["rev"])


@route("POST", "/api/orders", roles=MANAGER)
async def orders_create(c: Ctx):
    clean, errors = rules.validate_order(c.body, c.today, channels=await studio_channels(c))
    from .handlers_branches import check_branch, main_branch
    clean["branch_id"] = await check_branch(c, c.body.get("branch_id"))
    await _resolve_lines(c, clean, errors, clean["branch_id"] or await main_branch(c))
    await _resolve_svc(c, clean, errors)
    errors.update(rules.settle_payment(clean) if not errors.keys() & {"price", "paid"} else {})
    bonus = _bonus_field(c, errors)
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    # Повтор той же формы (двойной клик, повтор после обрыва связи) возвращает уже созданный заказ
    fid = experiments.form_id(c.body.get("form_id"))
    if fid:
        await repo.xact_lock(c.s, f"order-form:{c.tid}:{fid}")
        prev = await repo.order_by_form(c.s, fid)
        if prev:
            return 200, {"order": order_view(prev, "manager"), "repeat": True}
    # Проверка дублей и вставка — под одной блокировкой на дату, иначе параллельные запросы проходят проверку вместе
    await repo.xact_lock(c.s, f"order-day:{c.tid}:{clean['due_date']}")
    if not c.body.get("confirm_duplicate"):
        dups = rules.find_duplicates(clean, await repo.open_orders_on(c.s, clean["due_date"]))
        if dups:
            raise ApiError(409, "duplicate", "Похожий заказ уже есть", extra={"duplicates": [
                {"id": o["id"], "number": o["number"], "name": o["name"], "due_time": o["due_time"], "addr": o["addr"]} for o in dups]})
    client_id = await repo.upsert_client(c.s, c.tid, clean["name"], clean["phone"])
    clean["recipient_id"] = await repo.upsert_recipient(c.s, c.tid, client_id, clean.get("recipient_name", ""), clean.get("recipient_phone", ""))
    if bonus:
        await _check_bonus(c, client_id, 0, bonus, clean.get("price", 0))
        clean["bonus_used"] = bonus
    oid = await repo.insert_order(c.s, c.tid, c.user, clean, client_id, fid)
    if bonus:
        await repo.add_bonus(c.s, c.tid, c.user, client_id, -bonus, "redeem", "Оплата заказа бонусами", oid)
    note = rules.price_note(clean.get("price", 0) + bonus, rules.calc_price(clean.get("lines"), clean.get("pack_price"), clean.get("svc"))) if "price" in clean else ""
    await repo.add_event(c.s, c.tid, oid, c.user, "created", f"Заказ создан ({clean.get('channel', 'Телефон')})" + (f". {note}" if note else ""), rev=1)
    o = await repo.get_order(c.s, oid)
    if c.body.get("send"):
        await _send(c, o, "Отправлен флористу")
        o = await repo.get_order(c.s, oid)
    await _measure_create(c, oid, clean)
    return 201, {"order": order_view(o, "manager")}


async def _measure_create(c: Ctx, oid: str, clean: dict):
    """Э1 и Э2: связываем заказ с разбором и с формой, из которой его сохранили."""
    props = {"send": bool(c.body.get("send"))}
    fid = experiments.form_id(c.body.get("form_id"))
    if fid:
        props["form_id"] = fid
    pid = c.body.get("parse_id")
    if isinstance(pid, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", pid):
        row = await repo.parse_log_open(c.s, pid)
        if row:
            kept, changed = experiments.compare(row["digests"], clean, c.settings.jwt_secret)
            await repo.parse_log_link(c.s, pid, oid, kept, changed)
            props.update(parse_id=pid, kept=len(kept), changed=len(changed))
    await repo.track(c.s, c.tid, c.user["id"], "order_saved", props)


async def _load(c: Ctx, oid: str, lock=False) -> dict:
    o = await repo.get_order(c.s, uuid_ok(oid), lock=lock)
    if not o or not branch_allows(c, o.get("branch_id")):
        raise ApiError(404, "not_found", "Заказ не найден")
    return o


# ---------------- точки студии ----------------
def branch_scope(c: Ctx, requested: str | None = None) -> str | None:
    """Точка, которой ограничен запрос: у сотрудника, привязанного к точке, — всегда его точка (выбор в интерфейсе не важен);
    у остальных — выбранная в интерфейсе или None (все точки)."""
    fixed = c.user.get("branch_id") if c.user else None
    if fixed:
        return fixed
    return uuid_ok(requested) if requested else None


def branch_allows(c: Ctx, branch_id) -> bool:
    fixed = c.user.get("branch_id") if c.user else None
    return not fixed or not branch_id or branch_id == fixed


@route("GET", "/api/orders/{id}", roles=ANY)
async def order_get(c: Ctx):
    o = await _load(c, c.params["id"])
    role = c.user["role"]
    if role == "florist" and not (o["sent_rev"] > 0 and o["status"] in ("assembling", "ready")):
        raise ApiError(404, "not_found", "Заказ не найден или ещё не передан на сборку")
    events = await repo.order_events(c.s, o["id"])
    unread, unsent = split_changes(events, o)
    return {"order": order_view(o, role), "events": events_view(events, role),
            "unread_changes": events_view(unread, role), "unsent_changes": unsent if role != "florist" else []}


async def _check_stale(c: Ctx, o: dict, clean: dict) -> None:
    """Защита от потерянных правок. Клиент присылает base_rev — версию заказа, которую он открыл, — и только
    изменённые поля. Если с тех пор заказ правили, но другие поля, правки объединяются. Если те же поля
    изменились у обоих — 409 stale: показываем, что и кто поменял, ничего не перезаписывая."""
    raw = c.body.get("base_rev")
    if raw is None:
        return  # старый клиент: прежнее поведение
    try:
        base = int(raw)
    except (TypeError, ValueError):
        raise ApiError(422, "validation", "Неверная версия заказа", {"base_rev": "Целое число"})
    if base >= o["rev"]:
        return
    theirs = [dict(ch, actor=e["actor_name"]) for e in await repo.order_events(c.s, o["id"])
              if e["kind"] in ("edit", "payment") and (e["rev"] or 0) > base for ch in e["changes"]]
    clash = {ch["field"] for ch in theirs if ch["field"] in clean and rules._norm(clean[ch["field"]]) != rules._norm(o.get(ch["field"]))}
    if clash:
        raise ApiError(409, "stale", "Пока вы редактировали, заказ изменил другой сотрудник. Проверьте поля и сохраните ещё раз.",
                       {f: "Изменено другим сотрудником" for f in sorted(clash)},
                       {"order": order_view(o, "manager"), "theirs": [ch for ch in theirs if ch["field"] in clash]})


_PATCH_META = {"base_rev", "form_id", "notify"}


@route("PATCH", "/api/orders/{id}", roles=MANAGER)
async def order_patch(c: Ctx):
    o = await _load(c, c.params["id"], lock=True)
    # В выполненном заказе можно только отметить оплату: клиент часто доплачивает при получении
    pay_only = set(c.body) - _PATCH_META <= {"paid", "pay_method"}
    if o["status"] == "cancelled" or (o["status"] == "done" and not pay_only):
        raise ApiError(409, "closed", "Заказ закрыт, редактировать нельзя" + (" — можно только отметить оплату" if o["status"] == "done" else ""))
    clean, errors = rules.validate_order({"delivery": o["delivery"], **c.body}, c.today, require_all=False, allow_past=True,
                                         channels=await studio_channels(c) + [o["channel"]])
    await _resolve_lines(c, clean, errors, o.get("branch_id"))
    await _resolve_svc(c, clean, errors, o.get("svc"))
    if "items" not in errors and not clean.get("items", o["items"]) and not clean.get("lines", o["lines"]):
        errors["items"] = "Укажите состав букета"
    if clean.get("delivery") == "delivery" and not clean.get("addr", o["addr"]) and "addr" not in errors:
        errors["addr"] = "Укажите адрес доставки"
    if clean.get("delivery") == o["delivery"]:
        clean.pop("delivery")
    if not errors.keys() & {"price", "paid"}:
        errors.update(rules.settle_payment(clean, o))
    if "due_date" in clean and clean["due_date"] != o["due_date"] and rules.parse_date(clean["due_date"]) < c.today:
        errors["due_date"] = "Дата уже прошла"
    bonus = _bonus_field(c, errors) if "bonus_used" in c.body else None
    if errors:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errors)
    if bonus is not None and bonus != o["bonus_used"]:
        clean["bonus_used"] = bonus
    await _check_stale(c, o, clean)
    diff = rules.diff_order(o, clean)
    if not diff:
        return {"order": order_view(o, "manager"), "changed": False}
    client_id = None
    if "phone" in clean or "name" in clean:
        client_id = await repo.upsert_client(c.s, c.tid, clean.get("name", o["name"]), clean.get("phone", o["phone"]))
    moved = client_id and client_id != o["client_id"]
    if moved and (o["bonus_used"] or clean.get("bonus_used")):
        raise ApiError(422, "validation", "Бонусы списаны с другого заказчика. Сначала верните их (поставьте 0), потом меняйте телефон.",
                       {"bonus_used": "Списаны с прежнего заказчика"})
    new_price = clean.get("price", o["price"])
    if "bonus_used" in clean:
        await _check_bonus(c, o["client_id"], o["bonus_used"], clean["bonus_used"], new_price)
    elif o["bonus_used"] and "price" in clean and o["bonus_used"] > rules.bonus_cap(new_price + o["bonus_used"], (await repo.loyalty(c.s, c.tid))["bonus_max_pct"]):
        raise ApiError(422, "validation", "Бонусами оплачено больше, чем можно при такой сумме", {"bonus_used": "Уменьшите оплату бонусами"})
    if client_id or {"recipient_name", "recipient_phone"} & clean.keys():
        clean["recipient_id"] = await repo.upsert_recipient(c.s, c.tid, client_id or o["client_id"], clean.get("recipient_name", o["recipient_name"]),
                                                            clean.get("recipient_phone", o["recipient_phone"]))
    rev = await repo.update_order_fields(c.s, o["id"], clean, client_id)
    if "bonus_used" in clean:
        d = clean["bonus_used"] - o["bonus_used"]
        await repo.add_bonus(c.s, c.tid, c.user, o["client_id"], -d, "redeem" if d > 0 else "refund",
                             "Оплата заказа бонусами" if d > 0 else "Бонусы возвращены: оплату бонусами уменьшили", o["id"])
    payment = {d["field"] for d in diff} <= rules.PAYMENT_FIELDS
    await repo.add_event(c.s, c.tid, o["id"], c.user, "payment" if payment else "edit",
                         "Отмечена оплата" if payment else ", ".join(d["label"] for d in diff), changes=diff, rev=rev)
    eprops = {"order_id": o["id"], "fields": sorted(d["field"] for d in diff)}
    fid = experiments.form_id(c.body.get("form_id"))
    if fid:
        eprops["form_id"] = fid
    await repo.track(c.s, c.tid, c.user["id"], "order_edited", eprops)
    if o["status"] == "done" and "paid" in clean:
        await _accrue(c, await repo.get_order(c.s, o["id"]))
    if o["stock_done"] and "lines" in clean:
        await _restock(c, await repo.get_order(c.s, o["id"]))
    notified = False
    florist_relevant = any(d["field"] in rules.FLORIST_FIELDS for d in diff)
    if c.body.get("notify") and o["sent_rev"] > 0 and o["status"] in ("assembling", "ready") and florist_relevant:
        fresh = await repo.get_order(c.s, o["id"])
        back = " Заказ возвращён на сборку." if o["status"] == "ready" else ""
        await _send(c, fresh, "Изменения отправлены флористу." + back)
        notified = True
    return {"order": order_view(await repo.get_order(c.s, o["id"]), "manager"), "changed": True, "notified": notified}


@route("POST", "/api/orders/{id}/send", roles=MANAGER)
async def order_send(c: Ctx):
    o = await _load(c, c.params["id"], lock=True)
    if o["status"] in ("delivery", "done", "cancelled"):
        raise ApiError(409, "closed", "Этот заказ уже нельзя отправить на сборку")
    if o["status"] in ("assembling", "ready") and o["sent_rev"] >= o["rev"]:
        raise ApiError(409, "nothing_to_send", "Флорист уже получил актуальную версию заказа")
    text = "Отправлен флористу" if o["status"] == "new" else "Изменения отправлены флористу."
    if o["status"] == "ready":
        text += " Заказ возвращён на сборку."
    await _send(c, o, text)
    return {"order": order_view(await repo.get_order(c.s, o["id"]), "manager")}


@route("POST", "/api/orders/{id}/ack", roles=("florist",))
async def order_ack(c: Ctx):
    o = await _load(c, c.params["id"], lock=True)
    if o["status"] != "assembling" or o["sent_rev"] == 0:
        raise ApiError(409, "bad_state", "Заказ сейчас не на сборке")
    if int(c.body.get("rev", -1)) != o["sent_rev"]:
        raise ApiError(409, "stale", "Заказ только что изменили. Экран обновлён, прочитайте ещё раз.")
    if o["ack_rev"] < o["sent_rev"]:
        await repo.set_order(c.s, o["id"], ack_rev=o["sent_rev"])
        await repo.add_event(c.s, c.tid, o["id"], c.user, "ack", "Флорист прочитал", rev=o["sent_rev"])
    return {"order": order_view(await repo.get_order(c.s, o["id"]), c.user["role"])}


@route("POST", "/api/orders/{id}/complete", roles=("florist",))
async def order_complete(c: Ctx):
    o = await _load(c, c.params["id"], lock=True)
    if o["status"] != "assembling":
        raise ApiError(409, "bad_state", "Заказ сейчас не на сборке")
    if int(c.body.get("rev", -1)) != o["sent_rev"]:
        raise ApiError(409, "stale", "Заказ только что изменили. Экран обновлён, прочитайте ещё раз.")
    if o["ack_rev"] < o["sent_rev"]:
        raise ApiError(409, "unread", "Сначала нажмите «Прочитал» — в заказе есть изменения")
    checklist, n = c.body.get("checklist"), len(rules.florist_checks(o))
    if not isinstance(checklist, list) or len(checklist) != n or not all(x is True for x in checklist):
        raise ApiError(422, "validation", "Отметьте все пункты проверки", {"checklist": f"Нужно отметить {n} из {n}"})
    await repo.set_order(c.s, o["id"], status="ready")
    text = f"Букет собран (проверка {n} из {n})"
    if o["lines"] and not o["stock_done"]:
        text += await _write_off_lines(c, o)
        await repo.set_order(c.s, o["id"], stock_done=True)
    await repo.add_event(c.s, c.tid, o["id"], c.user, "complete", text, rev=o["sent_rev"])
    return {"order": order_view(await repo.get_order(c.s, o["id"]), c.user["role"])}


async def _write_off_lines(c: Ctx, o: dict) -> str:
    """Списывает цветы и материалы заказа со склада один раз. Если на складе меньше, чем в заказе, списывает
    сколько есть и пишет в журнал заказа, чего не хватило, — менеджер поправит остаток вручную."""
    short, minus = [], []
    neg = await repo.allow_negative(c.s, c.tid)  # студия разрешила минус: списываем полностью, накладная потом погасит
    # позиции блокируются по порядку id: два заказа с одинаковыми цветами не ждут друг друга по кругу
    for x in sorted(o["lines"], key=lambda x: str(x["item_id"])):
        item = await repo.stock_item(c.s, x["item_id"], lock=True)
        if not item:
            short.append(f"{x['name']} (удалена со склада)")
            continue
        q = int(x["qty"]) if neg else min(int(x["qty"]), max(item["qty"], 0))
        if q > 0 and not await repo.stock_change(c.s, c.tid, c.user, item["id"], -q, "writeoff", f"Заказ №{o['number']}", o["id"], allow_negative=neg):
            raise RuntimeError("остаток изменился под блокировкой")  # не должно случиться; откатываем весь «Букет собран»
        if q < int(x["qty"]):
            short.append(f"{x['name']} — не хватило {int(x['qty']) - q} {x.get('unit', '')}".strip())
        elif item["qty"] - q < 0:
            minus.append(f"{x['name']} {item['qty'] - q}")
    if minus:
        return ". Списано со склада; ушло в минус: " + ", ".join(minus)
    return ". Списано со склада" + (f"; не хватило: {', '.join(short)}" if short else "")


def _bonus_field(c: Ctx, errors: dict) -> int:
    v = rules.int_field(c.body.get("bonus_used"), 0, 100_000_000)
    if v is None:
        errors["bonus_used"] = "Бонусы — целое число от 0"
        return 0
    return v


async def _check_bonus(c: Ctx, client_id, old: int, new: int, price: int):
    """Оплата бонусами: не больше баланса клиента и не больше разрешённой доли цены. Клиент заблокирован до конца транзакции."""
    if new == old:
        return
    if not client_id:
        raise ApiError(422, "validation", "Бонусы есть только у заказчика с телефоном", {"bonus_used": "Укажите телефон заказчика"})
    cap = rules.bonus_cap(price + new, (await repo.loyalty(c.s, c.tid))["bonus_max_pct"])
    if new > cap:
        raise ApiError(422, "validation", f"Бонусами можно оплатить не больше {cap} ₸ этого заказа", {"bonus_used": f"Не больше {cap}"})
    balance = await repo.bonus_balance(c.s, client_id, lock=True)
    if new - old > balance:
        raise ApiError(422, "validation", f"У клиента только {max(balance, 0)} бонусов", {"bonus_used": f"Доступно {max(balance, 0)}"})


async def _accrue(c: Ctx, o: dict):
    """Бонусы за выполненный заказ — от полученных денег. Доплатили позже — доначисляем, исправили оплату вниз — списываем разницу."""
    if not o["client_id"]:
        return
    target = rules.bonus_accrual(o["price"], o["paid"], (await repo.loyalty(c.s, c.tid))["cashback_pct"])
    d = target - o["bonus_accrued"]
    if d:
        await repo.add_bonus(c.s, c.tid, c.user, o["client_id"], d, "accrue" if d > 0 else "revoke",
                             f"За заказ №{o['number']}" if d > 0 else f"Исправлена оплата заказа №{o['number']}", o["id"])
        await repo.set_order(c.s, o["id"], bonus_accrued=target)


async def _restock(c: Ctx, o: dict, cancel=False) -> str:
    """Склад по заказу, который уже собран: при отмене — всё списанное обратно; при правке состава — только разница.
    Позиции блокируются по порядку id, как при сборке. Возвращает текст для журнала."""
    have = await repo.order_stock_net(c.s, o["id"])
    want = {}
    if not cancel:
        for x in o["lines"] or []:
            want[str(x["item_id"])] = want.get(str(x["item_id"]), 0) + int(x["qty"])
    names = {str(x["item_id"]): x for x in o["lines"] or []}
    back, more, short = [], [], []
    for iid in sorted(set(have) | set(want)):
        d = want.get(iid, 0) - have.get(iid, 0)
        if not d:
            continue
        item = await repo.stock_item(c.s, iid, lock=True)
        if not item:
            short.append(f"{names.get(iid, {}).get('name', 'позиция')} (удалена со склада)")
            continue
        if d < 0:
            await repo.stock_change(c.s, c.tid, c.user, iid, -d, "receive", f"Возврат: заказ №{o['number']}" + (" отменён" if cancel else " изменён"), o["id"])
            back.append(f"{item['name']} {-d}")
        else:
            q = min(d, item["qty"])
            if q and not await repo.stock_change(c.s, c.tid, c.user, iid, -q, "writeoff", f"Заказ №{o['number']} (досписано)", o["id"]):
                raise RuntimeError("остаток изменился под блокировкой")
            if q:
                more.append(f"{item['name']} {q}")
            if q < d:
                short.append(f"{item['name']} — не хватило {d - q}")
    parts = ([f"возвращено на склад: {', '.join(back)}"] if back else []) + ([f"досписано: {', '.join(more)}"] if more else []) + \
            ([f"не хватило: {', '.join(short)}"] if short else [])
    text = "; ".join(parts)
    text = ". " + text[:1].upper() + text[1:] if text else ""
    if text and not cancel:
        await repo.add_event(c.s, c.tid, o["id"], c.user, "stock", "Склад пересчитан по новому составу" + text)
    return text


# Менеджер и директор могут сами отметить букет собранным: директор часто собирает сам или флорист забыл нажать.
# «Выполнен» при недоплате — только с принятой доплатой (pay) или явно «закрыть с долгом» (debt_ok + причина).
_TRANS = {"new": {"ready", "cancelled"}, "assembling": {"ready", "cancelled"}, "ready": {"delivery", "done", "cancelled"},
          "delivery": {"done", "cancelled"}, "cancelled": {"new"}}


def _tenge(n: int) -> str:
    return f"{n:,}".replace(",", "\u00a0") + " ₸"


async def _settle_on_done(c: Ctx, o: dict) -> str:
    """Перед закрытием заказа: принять доплату или подтвердить долг. Возвращает приписку к записи в истории."""
    left = o["price"] - o["paid"]
    if left <= 0:
        return ""
    pay = c.body.get("pay")
    if pay is not None:
        amt, method = pay.get("amount") if isinstance(pay, dict) else None, pay.get("method") if isinstance(pay, dict) else None
        if isinstance(amt, bool) or not isinstance(amt, int) or not 0 < amt <= left:
            raise ApiError(422, "validation", f"Доплата — от 1 до {_tenge(left)}", {"pay": f"Осталось {_tenge(left)}"})
        if method not in rules.PAY_METHODS:
            raise ApiError(422, "validation", "Выберите способ оплаты", {"pay": "Kaspi, наличные, карта или перевод"})
        paid = o["paid"] + amt
        await repo.set_order(c.s, o["id"], paid=paid, pay_method=method, pay=rules.pay_status(o["price"], paid))
        await repo.add_event(c.s, c.tid, o["id"], c.user, "payment", f"Принята доплата {_tenge(amt)} ({method})")
        left -= amt
        if left <= 0:
            return ""
    if c.body.get("debt_ok") is not True:
        raise ApiError(409, "unpaid", f"Заказ оплачен не полностью: осталось {_tenge(left)}", extra={"left": left, "paid": o["paid"], "price": o["price"]})
    if not str(c.body.get("reason") or "").strip():
        raise ApiError(422, "validation", "Напишите, почему заказ закрывается с долгом", {"reason": "Например: «доплатит в пятницу»"})
    return f". Закрыт с долгом {_tenge(left)}"


@route("POST", "/api/orders/{id}/status", roles=MANAGER)
async def order_status(c: Ctx):
    o = await _load(c, c.params["id"], lock=True)
    new = c.body.get("status")
    if new not in _TRANS.get(o["status"], set()):
        raise ApiError(409, "bad_transition", f"Нельзя перевести из «{rules.STATUS_RU[o['status']]}» в «{rules.STATUS_RU.get(new, '?')}»")
    extra = {"sent_rev": 0, "ack_rev": 0} if new == "new" else {}
    note = ""
    # открытку подписывает и вкладывает менеджер — подтверждает, когда букет уходит из студии
    if o["status"] == "ready" and new in ("delivery", "done") and (o.get("card") or "").strip():
        if c.body.get("card_ok") is not True:
            raise ApiError(409, "card_check", "Подтвердите, что открытка подписана и вложена в букет")
        note += ". Открытка вложена"
    if new == "done":
        note += await _settle_on_done(c, o)
    if new == "ready":
        note += ". Отметил(а) вместо флориста" if o["sent_rev"] > 0 else ". Собран без передачи флористу"
        if o["lines"] and not o["stock_done"]:
            note += await _write_off_lines(c, o)
            extra["stock_done"] = True
    if new == "cancelled":
        if o["bonus_used"]:
            # бонусы — клиенту обратно; сумма заказа снова полная, иначе при возобновлении он заплатит меньше
            await repo.add_bonus(c.s, c.tid, c.user, o["client_id"], o["bonus_used"], "refund", "Заказ отменён", o["id"])
            extra.update(bonus_used=0, price=o["price"] + o["bonus_used"])
            note += f". Бонусы возвращены клиенту: {o['bonus_used']}"
        if o["stock_done"] and c.body.get("return_stock", True) is not False:
            note += await _restock(c, o, cancel=True)
            extra["stock_done"] = False
    await repo.set_order(c.s, o["id"], status=new, **extra)
    reason = str(c.body.get("reason") or "").strip()[:200]
    await repo.add_event(c.s, c.tid, o["id"], c.user, "status", f"Статус: {rules.STATUS_RU[o['status']]} → {rules.STATUS_RU[new]}" + (f". {reason}" if reason else "") + note)
    if new == "done":
        await _accrue(c, await repo.get_order(c.s, o["id"]))
    return {"order": order_view(await repo.get_order(c.s, o["id"]), "manager")}


REOPEN_TO = ("ready", "delivery")


@route("POST", "/api/orders/{id}/reopen", roles=DIRECTOR)
async def order_reopen(c: Ctx):
    """Возврат из «Выполнен» (PRD-5) — только директор, с причиной. Одна транзакция: статус, откат начисленных бонусов
    (не больше, чем осталось у клиента — баланс в минус не уходит), красная метка в истории. Оплаты, касса и склад не меняются.
    Повторное «Выполнен» снова проверяет оплату и доначисляет бонусы так, что за заказ они начислены ровно один раз."""
    o = await _load(c, c.params["id"], lock=True)
    if o["status"] != "done":
        raise ApiError(409, "bad_transition", "Вернуть можно только выполненный заказ")
    to = c.body.get("status")
    reason = " ".join(str(c.body.get("reason") or "").split())
    errors = {}
    if to not in REOPEN_TO:
        errors["status"] = "Выберите «Собран» или «Доставка»"
    if not reason:
        errors["reason"] = "Напишите причину"
    elif len(reason) > 300:
        errors["reason"] = "Максимум 300 символов"
    if errors:
        raise ApiError(422, "validation", "Проверьте поля", errors)
    note = ""
    accrued = o["bonus_accrued"] or 0
    if accrued and o["client_id"]:
        bal = await repo.bonus_balance(c.s, o["client_id"], lock=True)
        take = min(accrued, max(bal, 0))
        if take:
            await repo.add_bonus(c.s, c.tid, c.user, o["client_id"], -take, "revoke", f"Заказ №{o['number']} возвращён из выполненных", o["id"])
            note += f". Бонусы клиента: −{take}"
        if take < accrued:
            note += f". Клиент уже потратил {accrued - take} бонусов из начисленных — их не списали"
        await repo.set_order(c.s, o["id"], status=to, reopened=o["reopened"] + 1, bonus_accrued=accrued - take)
    else:
        await repo.set_order(c.s, o["id"], status=to, reopened=o["reopened"] + 1)
    await repo.add_event(c.s, c.tid, o["id"], c.user, "reopen",
                         f"Возвращён из выполненных: {rules.STATUS_RU['done']} → {rules.STATUS_RU[to]}. Причина: {reason}{note}")
    return {"order": order_view(await repo.get_order(c.s, o["id"]), "manager")}


def _message(c: Ctx) -> str:
    text = str(c.body.get("text") or "").strip()
    if not text:
        raise ApiError(422, "validation", "Напишите сообщение", {"text": "Напишите сообщение"})
    if len(text) > 300:
        raise ApiError(422, "validation", "Слишком длинно", {"text": "Максимум 300 символов"})
    return text


@route("POST", "/api/orders/{id}/question", roles=("florist",))
async def order_question(c: Ctx):
    """Флорист спрашивает менеджера прямо из заказа: «нет пионов — чем заменить?». Вопрос виден на доске."""
    o = await _load(c, c.params["id"])
    if not (o["sent_rev"] > 0 and o["status"] in ("assembling", "ready")):
        raise ApiError(404, "not_found", "Заказ не найден или ещё не передан на сборку")
    await repo.add_event(c.s, c.tid, o["id"], c.user, "question", _message(c))
    return {"ok": True}


@route("POST", "/api/orders/{id}/answer", roles=MANAGER)
async def order_answer(c: Ctx):
    o = await _load(c, c.params["id"])
    if o["question"] != "open":
        raise ApiError(409, "no_question", "Открытого вопроса флориста нет")
    await repo.add_event(c.s, c.tid, o["id"], c.user, "answer", _message(c))
    return {"order": order_view(await repo.get_order(c.s, o["id"]), "manager")}


@route("GET", "/api/events", roles=MANAGER)
async def events_all(c: Ctx):
    kind = c.query.get("kind")
    if kind not in (None, "", "reopen"):
        raise ApiError(422, "validation", "Неизвестный фильтр журнала")
    return {"events": await repo.recent_events(c.s, 100, kind or None)}


# ---------------- клиенты ----------------
@route("GET", "/api/clients", roles=MANAGER)
async def clients_list(c: Ctx):
    f = _client_filter(c)
    if f:
        return {"clients": await repo.filter_clients(c.s, f), "filter": {k: f[k] for k in ("from", "to", "sum_min", "sum_max", "orders_min", "idle_days", "flower", "sort")}}
    return {"clients": await repo.list_clients(c.s, (c.query.get("q") or "").strip()[:100] or None)}


_FILTER_KEYS = ("sum_min", "sum_max", "orders_min", "idle_days", "from", "to", "flower")


def _client_filter(c: Ctx) -> dict | None:
    """Фильтр клиентов (PRD-4). Нет ни одного параметра — обычный список. Ошибки — по полям."""
    q = c.query
    if not any((q.get(k) or "").strip() for k in _FILTER_KEYS):
        return None
    errors = {}

    def num(k, lo, hi):
        v = (q.get(k) or "").strip().replace(" ", "")
        if not v:
            return None
        if not v.isdigit() or not lo <= int(v) <= hi:
            errors[k] = f"Целое число от {lo} до {hi:,}".replace(",", " ")
            return None
        return int(v)

    def day(k, default):
        v = (q.get(k) or "").strip()
        if not v:
            return default
        try:
            return date.fromisoformat(v)
        except ValueError:
            errors[k] = "Дата в формате ГГГГ-ММ-ДД"
            return default

    f = {"sum_min": num("sum_min", 0, 10**9) or 0, "sum_max": num("sum_max", 0, 10**9), "orders_min": num("orders_min", 0, 10000) or 0,
         "idle_days": num("idle_days", 1, 3650), "from": day("from", c.today.replace(month=1, day=1)), "to": day("to", c.today),
         "flower": " ".join((q.get("flower") or "").split())[:40] or None, "sort": "last" if q.get("sort") == "last" else "sum", "today": str(c.today)}
    if not errors and f["from"] > f["to"]:
        errors["from"] = "Начало периода позже конца"
    if not errors and f["sum_max"] is not None and f["sum_max"] < f["sum_min"]:
        errors["sum_max"] = "«До» меньше, чем «от»"
    if errors:
        raise ApiError(422, "validation", "Проверьте фильтр", errors)
    f["from"], f["to"] = str(f["from"]), str(f["to"])
    return f


@route("GET", "/api/clients/{id}", roles=MANAGER)
async def client_get(c: Ctx):
    cl = await repo.get_client(c.s, uuid_ok(c.params["id"]))
    if not cl:
        raise ApiError(404, "not_found", "Клиент не найден")
    orders = [order_view(o, "manager") for o in await repo.client_orders(c.s, cl["id"])]
    return {"client": cl, "orders": orders}


@route("PATCH", "/api/clients/{id}", roles=MANAGER)
async def client_patch(c: Ctx):
    cl = await repo.get_client(c.s, uuid_ok(c.params["id"]))
    if not cl:
        raise ApiError(404, "not_found", "Клиент не найден")
    note = str(c.body.get("note", cl["note"]))[:500]
    bd = c.body.get("birthday", cl["birthday"]) or None
    if bd and not rules.parse_date(bd):
        raise ApiError(422, "validation", "Неверная дата", {"birthday": "Формат ГГГГ-ММ-ДД"})
    return {"client": await repo.update_client(c.s, cl["id"], note, bd)}


# ---------------- склад ----------------
async def _stock_view(c: Ctx, branch=None) -> list[dict]:
    """Список склада для роли: флорист не видит цен продажи и закупки."""
    items = await repo.list_stock(c.s, branch)
    if c.user["role"] == "florist":
        for i in items:
            i.pop("price", None)
            i.pop("last_cost", None)
    return items


@route("GET", "/api/stock", roles=ANY)
async def stock_list(c: Ctx):
    return {"items": await _stock_view(c, branch_scope(c, c.query.get("branch"))), "allow_negative": await repo.allow_negative(c.s, c.tid),
            "reserve_days": await repo.reserve_days(c.s, c.tid)}


@route("POST", "/api/stock", roles=MANAGER)
async def stock_add(c: Ctx):
    need(c.body, "name")
    name = str(c.body["name"]).strip()[:80]
    try:
        qty, mn = int(c.body.get("qty", 0)), int(c.body.get("min_qty", 0))
        if qty < 0 or mn < 0 or qty > 1_000_000:
            raise ValueError
    except Exception:
        raise ApiError(422, "validation", "Количество — целое число от 0", {"qty": "Введите целое число"})
    unit = (str(c.body.get("unit") or "шт").strip() or "шт")[:10]
    price, kind = _price(c), _kind(c.body.get("kind") or "flower")
    try:
        from .handlers_branches import check_branch
        item = await repo.add_stock_item(c.s, c.tid, name, unit, qty, mn, price, kind, await check_branch(c, c.body.get("branch_id")), _aliases(c) or "")
    except Conflict:
        raise ApiError(409, "exists", "Такая позиция уже есть на складе", {"name": "Уже есть"})
    return 201, {"item": item}


def _price(c: Ctx) -> int:
    """Цена продажи за единицу, целые тенге. Пусто — 0 (позиция не участвует в расчёте суммы)."""
    raw = str(c.body.get("price") if c.body.get("price") is not None else "0").replace(" ", "").replace("\u00a0", "")
    try:
        p = int(raw or 0)
        if p < 0 or p > 10_000_000:
            raise ValueError
        return p
    except ValueError:
        raise ApiError(422, "validation", "Цена — целое число в тенге", {"price": "Введите целое число от 0"})


def _aliases(c: Ctx) -> str | None:
    """Другие названия позиции для поиска в заказе: «диантус, carnation». До 200 символов, через запятую."""
    if "aliases" not in c.body:
        return None
    parts = [p.strip() for p in str(c.body.get("aliases") or "").replace(";", ",").split(",")]
    v = ", ".join(p for p in parts if p)
    if len(v) > 200:
        raise ApiError(422, "validation", "Другие названия — до 200 символов", {"aliases": "Слишком длинно"})
    return v


def _kind(v) -> str:
    if v not in STOCK_KINDS:
        raise ApiError(422, "validation", "Тип позиции: цветы или материалы", {"kind": "Выберите тип"})
    return v


STOCK_KINDS = {"flower": "Цветы", "material": "Материалы"}


@route("PATCH", "/api/stock/{id}", roles=MANAGER)
async def stock_set_price(c: Ctx):
    price = _price(c) if "price" in c.body else None
    kind = _kind(c.body["kind"]) if "kind" in c.body else None
    aliases = _aliases(c)
    it = await repo.stock_item(c.s, uuid_ok(c.params["id"]))
    if it and not branch_allows(c, it["branch_id"]):
        raise ApiError(404, "not_found", "Позиция не найдена")
    row = await repo.set_stock_item(c.s, uuid_ok(c.params["id"]), price, kind, aliases)
    if not row:
        raise ApiError(404, "not_found", "Позиция не найдена")
    return {"item": row}


def _qty(c: Ctx) -> int:
    try:
        q = int(c.body.get("qty"))
        if q <= 0 or q > 100000:
            raise ValueError
        return q
    except Exception:
        raise ApiError(422, "validation", "Количество — целое число больше нуля", {"qty": "Введите число больше нуля"})


@route("POST", "/api/stock/{id}/receive", roles=MANAGER)
async def stock_receive(c: Ctx):
    q = _qty(c)
    it = await repo.stock_item(c.s, uuid_ok(c.params["id"]))
    if it and not branch_allows(c, it["branch_id"]):
        raise ApiError(404, "not_found", "Позиция не найдена")
    row = await repo.stock_change(c.s, c.tid, c.user, uuid_ok(c.params["id"]), q, "receive", str(c.body.get("reason") or "Приход")[:100])
    if not row:
        raise ApiError(404, "not_found", "Позиция не найдена")
    from .handlers_fin import stock_purchase  # сумма закупа сразу попадает в расходы
    await stock_purchase(c, row["name"], q, row["unit"], c.body.get("cost"))
    return {"item": row}


def _money_cell(v, lo=0, hi=10_000_000):
    """Цена из строки документа: пусто — None, иначе целые тенге в пределах [lo, hi]; ошибка — ValueError."""
    if v is None or str(v).strip() == "":
        return None
    n = int(str(v).replace(" ", "").replace("\u00a0", ""))
    if n < lo or n > hi:
        raise ValueError
    return n


DOC_DATE_BACK = 60  # накладную можно провести датой поставщика не раньше 60 дней назад


def _doc_date(c: Ctx) -> date:
    """Дата документа поставщика: по умолчанию сегодня; не в будущем и не раньше 60 дней назад (дальше — уже закрытые месяцы)."""
    v = str(c.body.get("doc_date") or "").strip()
    if not v:
        return c.today
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise ApiError(422, "validation", "Дата накладной в формате ГГГГ-ММ-ДД", {"doc_date": "Неверная дата"})
    if d > c.today:
        raise ApiError(422, "validation", "Дата накладной ещё не наступила", {"doc_date": "Дата в будущем"})
    if d < c.today - timedelta(days=DOC_DATE_BACK):
        raise ApiError(422, "validation", f"Накладная старше {DOC_DATE_BACK} дней — проведите её сегодняшней датой", {"doc_date": f"Не раньше чем {DOC_DATE_BACK} дней назад"})
    return d


def _idem(c: Ctx):
    k = str(c.body.get("idem") or "").strip()
    if k and not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", k):
        raise ApiError(422, "validation", "Неверный ключ повтора")
    return k or None


@route("POST", "/api/stock/receive-batch", roles=MANAGER)
async def stock_receive_batch(c: Ctx):
    """Приход по накладной (PRD-1): в строке — пришло, закупочная цена за единицу и, если меняется, новая продажная цена.
    Итог = сумма строк, считается здесь заново (цифрам из браузера не доверяем); сверяется с суммой документа.
    Всё или ничего; повтор с тем же ключом (двойной клик, обрыв связи) не проводит накладную второй раз."""
    from .domain import finance as fin
    rows, new_rows = c.body.get("rows"), c.body.get("new") or []
    if not isinstance(rows, list) or not isinstance(new_rows, list) or len(rows) + len(new_rows) > 300:
        raise ApiError(422, "validation", "Неверный формат накладной")
    number = str(c.body.get("number") or "").strip()[:40]
    supplier = str(c.body.get("supplier") or "").strip()[:80]
    legacy = str(c.body.get("reason") or "").strip()  # старый клиент присылал поставщика или номер одной строкой
    account = str(c.body.get("account") or fin.ACCOUNTS[0])
    if account not in fin.ACCOUNTS:
        raise ApiError(422, "validation", "Выберите способ оплаты из списка", {"account": "Нет такого способа"})
    if number:
        reason = f"Накладная №{number}" + (f", {supplier}" if supplier else "")
    else:
        reason = f"Накладная: {supplier}" if supplier else legacy or "Приход по накладной"
    reason, supplier = reason[:100], supplier or legacy[:80]
    doc_date = _doc_date(c)
    from .handlers_branches import check_branch
    branch = await check_branch(c, c.body.get("branch_id"))
    errors, lines = {}, []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ApiError(422, "validation", "Неверный формат накладной")
        try:
            q = int(r.get("qty"))
            if q <= 0 or q > 100000:
                raise ValueError
        except Exception:
            errors[f"rows.{i}"] = "Количество — целое число больше нуля"
            continue
        try:
            cost, price = _money_cell(r.get("cost")), _money_cell(r.get("price"))
        except Exception:
            errors[f"rows.{i}"] = "Цена — целое число от 0 до 10 000 000"
            continue
        lines.append({"id": uuid_ok(str(r.get("item_id") or "")), "qty": q, "cost": cost, "price": price})
    clean_new = []
    for i, r in enumerate(new_rows):
        name = str((r or {}).get("name") or "").strip()[:80]
        try:
            q, p = int(r.get("qty")), _money_cell(r.get("price")) or 0
            cost = _money_cell(r.get("cost"))
            if q <= 0 or q > 100000:
                raise ValueError
        except Exception:
            errors[f"new.{i}"] = "Количество больше нуля, цены — целые числа от 0"
            continue
        if not name:
            errors[f"new.{i}"] = "Укажите название"
            continue
        clean_new.append({"name": name, "qty": q, "price": p, "cost": cost, "unit": (str(r.get("unit") or "шт").strip() or "шт")[:10], "kind": _kind(r.get("kind") or "flower")})
    try:
        doc_total = _money_cell(c.body.get("doc_total", c.body.get("cost")), 1, 1_000_000_000)
    except Exception:
        errors["doc_total"] = "Сумма — целое число больше нуля"
        doc_total = None
    if errors:
        raise ApiError(422, "validation", "Проверьте строки накладной", errors)
    if not lines and not clean_new:
        raise ApiError(422, "validation", "Укажите количество хотя бы у одной позиции")
    total = sum(x["qty"] * x["cost"] for x in lines + clean_new if x["cost"] is not None)
    if total > 1_000_000_000:
        raise ApiError(422, "validation", "Сумма накладной больше 1 000 000 000 ₸ — проверьте цены")
    if total and doc_total is not None and doc_total != total and c.body.get("doc_ok") is not True:
        raise ApiError(409, "doc_mismatch", f"Сумма строк {total:,} ₸ не совпадает с суммой по документу {doc_total:,} ₸".replace(",", " "),
                       extra={"total": total, "doc_total": doc_total, "diff": total - doc_total})
    ids = {x["id"] for x in lines}
    found = {r["id"] for r in await repo.stock_by_ids(c.s, list(ids))}
    if ids - found:
        raise ApiError(404, "not_found", "Некоторых позиций уже нет на складе — обновите страницу")
    doc = await repo.add_stock_doc(c.s, c.tid, c.user, kind="receipt", lines=len(lines) + len(clean_new), number=number, supplier=supplier,
                                   reason=reason, total=total, doc_total=doc_total, account=account, branch=branch, idem=_idem(c),
                                   doc_date=doc_date.isoformat())
    if doc is None:  # этот документ уже проведён — повтор не меняет остатки и расходы
        return {"received": 0, "duplicate": True, "items": await repo.list_stock(c.s)}
    for iid in sorted(ids):  # один порядок блокировок — без взаимных ожиданий с параллельной сборкой
        it = await repo.stock_item(c.s, iid, lock=True)
        if it and not branch_allows(c, it["branch_id"]):
            raise ApiError(404, "not_found", "Позиция не найдена")
    for x in lines:
        await repo.stock_change(c.s, c.tid, c.user, x["id"], x["qty"], "receive", reason, doc_id=doc["id"], unit_cost=x["cost"])
        if x["cost"] is not None:
            await repo.set_last_cost(c.s, x["id"], x["cost"])
        if x["price"] is not None:
            await repo.set_stock_item(c.s, x["id"], price=x["price"])
    for n in clean_new:
        try:
            item = await repo.add_stock_item(c.s, c.tid, n["name"], n["unit"], 0, 0, n["price"], n["kind"], branch)
        except Conflict:
            raise ApiError(409, "exists", f"«{n['name']}» уже есть на складе — укажите количество в его строке", {"new": n["name"]})
        await repo.stock_change(c.s, c.tid, c.user, item["id"], n["qty"], "receive", reason, doc_id=doc["id"], unit_cost=n["cost"])
        if n["cost"] is not None:
            await repo.set_last_cost(c.s, item["id"], n["cost"])
    from .handlers_fin import stock_purchase_total  # итог накладной — один расход (без цен в строках — сумма документа, как раньше)
    await stock_purchase_total(c, reason, len(lines) + len(clean_new), total or doc_total, account, doc["id"], doc_date)
    return {"received": len(lines) + len(clean_new), "total": total, "doc_id": doc["id"], "items": await repo.list_stock(c.s)}


@route("POST", "/api/stock/writeoff-batch", roles=ANY)
async def stock_writeoff_batch(c: Ctx):
    """Акт списания (PRD-2): много позиций, одна причина, всё или ничего. Сумма потерь — по последней закупочной цене."""
    rows = c.body.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > 300:
        raise ApiError(422, "validation", "Добавьте в акт хотя бы одну позицию")
    reason = str(c.body.get("reason") or "").strip()[:60]
    note = str(c.body.get("note") or "").strip()[:200]
    if not reason:
        raise ApiError(422, "validation", "Укажите причину списания", {"reason": "Обязательное поле"})
    errors, qty_by_id = {}, {}
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ApiError(422, "validation", "Неверный формат акта")
        try:
            q = int(r.get("qty"))
            if q <= 0 or q > 100000:
                raise ValueError
        except Exception:
            errors[f"rows.{i}"] = "Количество — целое число больше нуля"
            continue
        iid = uuid_ok(str(r.get("item_id") or ""))
        qty_by_id[iid] = qty_by_id.get(iid, 0) + q
    if errors:
        raise ApiError(422, "validation", "Проверьте строки акта", errors)
    cost = {r["id"]: r["last_cost"] or 0 for r in await repo.stock_by_ids(c.s, list(qty_by_id))}
    if set(qty_by_id) - set(cost):
        raise ApiError(404, "not_found", "Некоторых позиций уже нет на складе — обновите страницу")
    loss = sum(q * cost[iid] for iid, q in qty_by_id.items())  # сумма потерь по последней закупочной цене, целые ₸
    neg = await repo.allow_negative(c.s, c.tid)
    doc = await repo.add_stock_doc(c.s, c.tid, c.user, kind="writeoff", lines=len(qty_by_id), reason=reason, note=note, idem=_idem(c),
                                   total=min(loss, 1_000_000_000), branch=c.user.get("branch_id"))
    if doc is None:
        return {"written_off": 0, "duplicate": True, "items": await _stock_view(c)}
    short = {}
    for iid in sorted(qty_by_id):
        it = await repo.stock_item(c.s, iid, lock=True)
        if not it or not branch_allows(c, it["branch_id"]):
            raise ApiError(404, "not_found", "Позиция не найдена")
        if not neg and qty_by_id[iid] > it["qty"]:
            short[iid] = f"На складе только {it['qty']} {it['unit']}"
    if short:  # ничего не списываем; строки с нехваткой подсвечиваются
        fields = {f"rows.{i}": short[uuid_ok(str(r.get('item_id')))] for i, r in enumerate(rows) if uuid_ok(str(r.get("item_id"))) in short}
        raise ApiError(422, "insufficient", "Нельзя списать больше, чем есть на складе", fields)
    why = f"Акт списания: {reason}" + (f" ({note})" if note else "")
    for iid, q in qty_by_id.items():
        await repo.stock_change(c.s, c.tid, c.user, iid, -q, "writeoff", why[:100], doc_id=doc["id"], unit_cost=cost[iid] or None, allow_negative=neg)
    return {"written_off": len(qty_by_id), "doc_id": doc["id"], "items": await _stock_view(c),
            **({"loss": loss} if c.user["role"] != "florist" else {})}  # сумма потерь — по закупочным ценам, флористу не нужна


@route("GET", "/api/stock/docs", roles=MANAGER)
async def stock_docs(c: Ctx):
    """Журнал накладных и актов списания: суммы закупа видят только менеджер и директор."""
    return {"docs": await repo.stock_docs(c.s, 50, branch_scope(c, c.query.get("branch")))}


@route("POST", "/api/stock/docs/{id}/cancel", roles=DIRECTOR)
async def stock_doc_cancel(c: Ctx):
    """Отмена накладной (PRD-1) — только директор, с причиной: обратные движения по каждой строке, только если остатка хватает
    (цветы из накладной ещё не проданы и не списаны); расход «Закуп» по накладной удаляется. Продажные и закупочные цены
    позиций не откатываются. Шапка остаётся в журнале с отметкой «Отменена»."""
    doc = await repo.stock_doc(c.s, uuid_ok(c.params["id"]), lock=True)
    if not doc or not branch_allows(c, doc["branch_id"]):
        raise ApiError(404, "not_found", "Накладная не найдена")
    if doc["kind"] != "receipt":
        raise ApiError(409, "not_receipt", "Отменить можно только накладную прихода")
    if doc["cancelled_at"]:
        raise ApiError(409, "cancelled", "Накладная уже отменена")
    why = " ".join(str(c.body.get("reason") or "").split())
    if not why:
        raise ApiError(422, "validation", "Напишите причину отмены", {"reason": "Обязательное поле"})
    if len(why) > 200:
        raise ApiError(422, "validation", "Слишком длинно", {"reason": "Максимум 200 символов"})
    moves = [m for m in await repo.doc_moves(c.s, doc["id"]) if m["qty"] > 0]
    short = []
    for m in moves:  # блокировки в порядке id — как при сборке и приходе
        it = await repo.stock_item(c.s, m["item_id"], lock=True)
        if not it or it["qty"] < m["qty"]:
            short.append(f"{m['name']}: пришло {m['qty']}, на складе {it['qty'] if it else 0} {m['unit']}")
    if short:
        raise ApiError(409, "insufficient", "Часть цветов из накладной уже продана или списана — отменить нельзя. " + "; ".join(short[:5]),
                       extra={"short": short})
    label = f"Отмена накладной{' №' + doc['number'] if doc['number'] else ''}: {why}"[:100]
    for m in moves:
        await repo.stock_change(c.s, c.tid, c.user, m["item_id"], -m["qty"], "writeoff", label, doc_id=doc["id"])
    from . import repo_fin
    removed = await repo_fin.delete_stock_expense(c.s, doc["id"])
    await repo.cancel_stock_doc(c.s, doc["id"], c.user, why)
    return {"ok": True, "returned": len(moves), "expense_removed": removed, "items": await _stock_view(c)}


@route("GET", "/api/stock/losses", roles=MANAGER)
async def stock_losses(c: Ctx):
    """Отчёт «Потери» за месяц: по причинам и позициям, количество и сумма по закупочной цене."""
    m = str(c.query.get("month") or c.today.strftime("%Y-%m"))
    try:
        start = date.fromisoformat(m + "-01")
    except ValueError:
        raise ApiError(422, "validation", "Месяц в формате ГГГГ-ММ", {"month": "Неверный месяц"})
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    rows = await repo.losses(c.s, start.isoformat(), end.isoformat(), branch_scope(c, c.query.get("branch")))
    by = {}
    for r in rows:
        g = by.setdefault(r["reason"], {"reason": r["reason"], "qty": 0, "amount": 0, "items": []})
        g["amount"] += r["amount"] or 0
        g["items"].append({k: r[k] for k in ("item_id", "name", "unit", "qty", "amount", "estimated")})
    groups = sorted(by.values(), key=lambda g: -g["amount"])
    for g in groups:
        g["lines"] = len(g["items"])
        g.pop("qty")
    return {"month": start.strftime("%Y-%m"), "total": sum(g["amount"] for g in groups), "groups": groups,
            "estimated": any(r["estimated"] for r in rows)}


@route("PATCH", "/api/settings/stock", roles=DIRECTOR)
async def stock_settings(c: Ctx):
    """Настройки склада (директор): «минус по складу» и горизонт резерва (null — все открытые заказы, 1–60 дней)."""
    b = c.body
    if not ({"allow_negative", "reserve_days"} & set(b)):
        raise ApiError(422, "validation", "Неверное значение настройки")
    if "allow_negative" in b and not isinstance(b["allow_negative"], bool):
        raise ApiError(422, "validation", "Неверное значение настройки")
    rd = b.get("reserve_days")
    if "reserve_days" in b and rd is not None and (isinstance(rd, bool) or not isinstance(rd, int) or not 1 <= rd <= 60):
        raise ApiError(422, "validation", "Резерв — от 1 до 60 дней или все заказы", {"reserve_days": "От 1 до 60 дней"})
    await deny_in_demo(c, "менять настройки склада")
    if "allow_negative" in b:
        await repo.set_allow_negative(c.s, c.tid, b["allow_negative"])
    if "reserve_days" in b:
        await repo.set_reserve_days(c.s, c.tid, rd)
    return {"allow_negative": await repo.allow_negative(c.s, c.tid), "reserve_days": await repo.reserve_days(c.s, c.tid)}


@route("POST", "/api/stock/{id}/writeoff", roles=ANY)
async def stock_writeoff(c: Ctx):
    q = _qty(c)
    reason = str(c.body.get("reason") or "").strip()[:100]
    if not reason:
        raise ApiError(422, "validation", "Укажите причину списания", {"reason": "Обязательное поле"})
    item = await repo.stock_item(c.s, uuid_ok(c.params["id"]))
    if not item or not branch_allows(c, item["branch_id"]):
        raise ApiError(404, "not_found", "Позиция не найдена")
    row = await repo.stock_change(c.s, c.tid, c.user, item["id"], -q, "writeoff", reason, allow_negative=await repo.allow_negative(c.s, c.tid))
    if not row:
        raise ApiError(409, "insufficient", f"На складе только {item['qty']}, списать {q} нельзя")
    return {"item": row}


@route("GET", "/api/stock/moves", roles=ANY)
async def stock_moves(c: Ctx):
    return {"moves": await repo.stock_moves(c.s, 80, branch_scope(c, c.query.get("branch")))}


# ---------------- команда ----------------
async def is_demo(c: Ctx) -> bool:
    t = await repo.tenant_info(c.s, c.tid)
    return bool(t and t["is_demo"])


async def deny_in_demo(c: Ctx, what: str) -> None:
    """Демо-студия общая для всех: действия, которые меняют доступ или настройки для других, в ней закрыты."""
    if await is_demo(c):
        raise ApiError(403, "demo_readonly", f"В демо-студии нельзя {what}. Зарегистрируйте свою студию — это бесплатно.")


@route("GET", "/api/team", roles=MANAGER)
async def team_list(c: Ctx):
    users = await repo.list_team(c.s)
    if await is_demo(c):  # почты в демо не показываем
        users = [{**u, "email": ""} for u in users]
    return {"users": users}


@route("POST", "/api/team", roles=MANAGER)
async def team_add(c: Ctx):
    await deny_in_demo(c, "добавлять сотрудников")
    need(c.body, "name", "email", "password")
    name, email, pw = str(c.body["name"]).strip(), str(c.body["email"]).strip().lower(), str(c.body["password"])
    role = c.body.get("role", "florist")
    also_florist = bool(c.body.get("also_florist")) and role != "florist"
    errs = {}
    if role not in ("manager", "florist", "director"):
        errs["role"] = "Роль: manager, florist или director"
    elif role == "director" and c.user["role"] != "director":
        errs["role"] = "Добавить директора может только директор"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
        errs["email"] = "Введите почту, например name@mail.kz"
    if len(pw) < 8:
        errs["password"] = "Пароль — минимум 8 символов"
    if not (1 <= len(name) <= 80):
        errs["name"] = "Имя от 1 до 80 символов"
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    if await repo.auth_by_email(c.s, email):
        raise ApiError(409, "email_taken", "Эта почта уже зарегистрирована", {"email": "Эта почта уже зарегистрирована"})
    h = await asyncio.to_thread(hash_password, pw)
    return 201, {"user": await repo.add_user(c.s, c.tid, email, name, role, h, also_florist)}


@route("POST", "/api/team/{id}/roles", roles=MANAGER)
async def team_roles(c: Ctx):
    """Роль сотрудника и совмещение «ещё и флорист». Права ролей фиксированы и проверяются на сервере."""
    await deny_in_demo(c, "менять роли сотрудников")
    uid = uuid_ok(c.params["id"])
    target = next((u for u in await repo.list_team(c.s) if u["id"] == uid), None)
    if not target:
        raise ApiError(404, "not_found", "Сотрудник не найден")
    role = c.body.get("role", target["role"])
    if role not in ("manager", "florist", "director"):
        raise ApiError(422, "validation", "Выберите роль", {"role": "manager, florist или director"})
    if c.user["role"] != "director" and "director" in (role, target["role"]):
        raise ApiError(403, "forbidden", "Назначать и менять директора может только директор")
    if uid == c.user["id"] and role != target["role"]:
        raise ApiError(409, "self", "Нельзя сменить роль самому себе — попросите директора")
    also = bool(c.body.get("also_florist", target["also_florist"])) and role != "florist"
    return {"user": await repo.set_user_roles(c.s, uid, role, also)}


@route("GET", "/api/settings/channels", roles=MANAGER)
async def channels_get(c: Ctx):
    return {"channels": await studio_channels(c), "suggest": rules.CHANNEL_SUGGEST, "default": rules.CHANNELS}


@route("PUT", "/api/settings/channels", roles=DIRECTOR)
async def channels_put(c: Ctx):
    await deny_in_demo(c, "менять список каналов")
    channels, err = rules.clean_channels(c.body.get("channels"))
    if err:
        raise ApiError(422, "validation", err, {"channels": err})
    await repo.set_channels(c.s, c.tid, channels)
    return {"channels": channels}


@route("POST", "/api/team/{id}/active", roles=MANAGER)
async def team_active(c: Ctx):
    await deny_in_demo(c, "отключать и включать сотрудников")
    uid = uuid_ok(c.params["id"])
    if uid == c.user["id"]:
        raise ApiError(409, "self", "Нельзя отключить самого себя")
    target = next((u for u in await repo.list_team(c.s) if u["id"] == uid), None)
    if target and target["role"] == "director" and c.user["role"] != "director":
        raise ApiError(403, "forbidden", "Отключить директора может только директор")
    row = await repo.set_user_active(c.s, uid, bool(c.body.get("active")))
    if not row:
        raise ApiError(404, "not_found", "Сотрудник не найден")
    return {"user": row}
