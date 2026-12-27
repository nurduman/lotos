"""Первые шаги новой студии (PRD-6): чек-лист, приглашение сотрудника ссылкой, смена и сброс пароля, шаблон склада.

Ссылки приглашения и сброса — одноразовые, 256 бит случайности; в базе хранится только SHA-256.
Без входа в систему ссылку читают и гасят функции владельца (sql/023_first_steps.sql), под общим ограничителем попыток.
Писем нет (отдельное решение), поэтому ссылку сотруднику передаёт тот, кто её создал, — в WhatsApp или лично.
"""
import asyncio
import hashlib
import re
import secrets

from . import limits, repo
from .errors import ApiError, Conflict
from .handlers import ANY, DIRECTOR, MANAGER, Ctx, _login_result, deny_in_demo, route, uuid_ok
from .security import hash_password, verify_password

INVITE_HOURS, RESET_HOURS = 72, 24
LINK_RULES = (("link_ip", 30, 900),)
PW_RULES = (("pw_user", 10, 900),)
BAD_LINK = "Ссылка недействительна: её уже использовали, отозвали или прошёл срок. Попросите новую."
STEPS = ("order", "team", "stock", "fixed", "payroll")

# Шаблон склада: типовые позиции цветочной студии в Казахстане (PRD-6, вопрос 2 — список уточняется по отзывам студий).
# (название, вид, единица, другие названия для поиска в заказе)
TEMPLATE = [
    ("Роза одноголовая", "flower", "шт", "роза, rose"),
    ("Роза кустовая", "flower", "шт", "кустовая роза, спрей"),
    ("Пион", "flower", "шт", "пионы, peony"),
    ("Тюльпан", "flower", "шт", "тюльпаны, tulip"),
    ("Хризантема одноголовая", "flower", "шт", "хризантема, бакарди"),
    ("Хризантема кустовая", "flower", "шт", "кустовая хризантема, сантини"),
    ("Гвоздика", "flower", "шт", "диантус, carnation"),
    ("Альстромерия", "flower", "шт", "альстрёмерия"),
    ("Эустома", "flower", "шт", "лизиантус"),
    ("Гербера", "flower", "шт", "герберы"),
    ("Гортензия", "flower", "шт", "hydrangea"),
    ("Ирис", "flower", "шт", "ирисы"),
    ("Лилия", "flower", "шт", "лилии"),
    ("Ранункулюс", "flower", "шт", "лютик"),
    ("Маттиола", "flower", "шт", "матиола, левкой"),
    ("Фрезия", "flower", "шт", "фрезии"),
    ("Гипсофила", "flower", "шт", "гипсофилла"),
    ("Калла", "flower", "шт", "каллы, зантедеския"),
    ("Эвкалипт", "flower", "ветка", "eucalyptus"),
    ("Писташ", "flower", "ветка", "фисташка, лентискус"),
    ("Рускус", "flower", "ветка", "иглица"),
    ("Салал", "flower", "лист", "гаультерия"),
    ("Плёнка матовая", "material", "лист", "пленка"),
    ("Бумага крафт", "material", "лист", "крафт"),
    ("Фетр", "material", "лист", "фетровая бумага"),
    ("Лента атласная", "material", "м", "лента"),
    ("Коробка шляпная", "material", "шт", "шляпная коробка"),
    ("Корзина", "material", "шт", "корзинка"),
    ("Флористическая губка", "material", "шт", "оазис"),
    ("Открытка", "material", "шт", "карточка"),
]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _password(v, field="password") -> str:
    pw = str(v or "")
    if len(pw) < 8:
        raise ApiError(422, "validation", "Пароль — минимум 8 символов", {field: "Минимум 8 символов"})
    if len(pw) > 200:
        raise ApiError(422, "validation", "Пароль — не длиннее 200 символов", {field: "Слишком длинный"})
    return pw


# ---------------- чек-лист «Первые шаги» ----------------
async def _steps(c: Ctx) -> dict:
    r = await c.s.one("""SELECT EXISTS (SELECT 1 FROM orders) AS "order",
        (SELECT count(*) FROM users WHERE active) > 1 AS team,
        EXISTS (SELECT 1 FROM stock_items) AS stock,
        EXISTS (SELECT 1 FROM fin_recurring WHERE active) AS fixed,
        EXISTS (SELECT 1 FROM fin_staff WHERE active AND user_id IS NOT NULL) AS payroll,
        t.first_steps_hidden AS hidden, t.first_steps_seen AS seen
        FROM tenants t""")
    done = {k: bool(r[k]) for k in STEPS}
    fresh = [k for k in STEPS if done[k] and k not in (r["seen"] or [])]
    if fresh:  # событие для метрики — один раз на шаг
        await c.s.run("UPDATE tenants SET first_steps_seen = first_steps_seen || CAST(CAST(:f AS text) AS text[])", {"f": "{" + ",".join(fresh) + "}"})
        for k in fresh:
            await repo.track(c.s, c.tid, c.user["id"], "onboarding_step_done", {"step": k})
    return {"hidden": bool(r["hidden"]), "steps": [{"key": k, "done": done[k]} for k in STEPS],
            "done": sum(done.values()), "total": len(STEPS)}


@route("GET", "/api/first-steps", roles=DIRECTOR)
async def first_steps(c: Ctx):
    return await _steps(c)


@route("POST", "/api/first-steps/hide", roles=DIRECTOR)
async def first_steps_hide(c: Ctx):
    hidden = c.body.get("hidden", True)
    if not isinstance(hidden, bool):
        raise ApiError(422, "validation", "hidden — true или false", {"hidden": "true или false"})
    st = await _steps(c)
    await c.s.run("UPDATE tenants SET first_steps_hidden = CAST(:h AS text)::boolean", {"h": hidden})
    if hidden and not st["hidden"]:
        await repo.track(c.s, c.tid, c.user["id"], "onboarding_hidden", {"steps_done": st["done"]})
    return {**st, "hidden": hidden}


# ---------------- шаблон склада ----------------
@route("GET", "/api/first-steps/stock-template", roles=MANAGER)
async def stock_template(c: Ctx):
    have = {r["name"].lower() for r in await c.s.fetch("SELECT name FROM stock_items")}
    return {"items": [{"name": n, "kind": k, "unit": u, "aliases": a, "exists": n.lower() in have} for n, k, u, a in TEMPLATE]}


@route("POST", "/api/first-steps/stock-template", roles=MANAGER)
async def stock_template_add(c: Ctx):
    names = c.body.get("names")
    if not isinstance(names, list) or not names or len(names) > len(TEMPLATE):
        raise ApiError(422, "validation", "Отметьте хотя бы одну позицию", {"names": "Отметьте позиции"})
    by_name = {t[0]: t for t in TEMPLATE}
    if any(not isinstance(n, str) or n not in by_name for n in names):
        raise ApiError(422, "validation", "Можно добавить только позиции из шаблона", {"names": "Неизвестная позиция"})
    from .handlers_branches import check_branch
    branch = await check_branch(c, c.body.get("branch_id"))
    have = {r["name"].lower() for r in await c.s.fetch("SELECT name FROM stock_items")}
    added, skipped = [], []
    for n in dict.fromkeys(names):
        name, kind, unit, aliases = by_name[n]
        if name.lower() in have:
            skipped.append(name)
            continue
        try:
            await repo.add_stock_item(c.s, c.tid, name, unit, 0, 0, 0, kind, branch, aliases)
            added.append(name)
        except Conflict:
            skipped.append(name)
    return 201, {"added": added, "skipped": skipped}


# ---------------- приглашения ----------------
@route("GET", "/api/team/invites", roles=MANAGER)
async def invites_list(c: Ctx):
    rows = await c.s.fetch("""SELECT k.id, k.role, k.created_at, k.expires_at, coalesce(u.name, '') AS created_by
        FROM user_tokens k LEFT JOIN users u ON u.id = k.created_by
        WHERE k.kind = 'invite' AND k.used_at IS NULL AND k.revoked_at IS NULL AND k.expires_at > now()
        ORDER BY k.created_at DESC LIMIT 50""")
    return {"invites": rows}


@route("POST", "/api/team/invites", roles=MANAGER)
async def invite_create(c: Ctx):
    await deny_in_demo(c, "приглашать сотрудников")
    role = c.body.get("role")
    if role not in ("manager", "florist", "director"):
        raise ApiError(422, "validation", "Выберите роль", {"role": "Менеджер, флорист или директор"})
    if role == "director" and c.user["role"] != "director":
        raise ApiError(422, "validation", "Пригласить директора может только директор", {"role": "Только директор"})
    n = await c.s.one("SELECT count(*) AS n FROM user_tokens WHERE kind = 'invite' AND created_at > now() - interval '1 day'")
    if int(n["n"]) >= 30:
        raise ApiError(429, "too_many", "Слишком много приглашений за сутки. Отзовите лишние или подождите.")
    token = secrets.token_urlsafe(32)
    row = await c.s.one("""INSERT INTO user_tokens (tenant_id, kind, token_hash, role, created_by, expires_at)
        VALUES (CAST(:t AS uuid), 'invite', :h, :r, CAST(:u AS uuid), now() + make_interval(hours => CAST(:hr AS text)::int))
        RETURNING id, role, created_at, expires_at""", {"t": c.tid, "h": _hash(token), "r": role, "u": c.user["id"], "hr": INVITE_HOURS})
    await repo.track(c.s, c.tid, c.user["id"], "invite_created", {"role": role})
    return 201, {"invite": row, "token": token, "path": f"/#join/{token}"}


@route("POST", "/api/team/invites/{id}/revoke", roles=MANAGER)
async def invite_revoke(c: Ctx):
    row = await c.s.one("""UPDATE user_tokens SET revoked_at = now() WHERE id = CAST(:i AS uuid) AND kind = 'invite'
        AND used_at IS NULL AND revoked_at IS NULL RETURNING id""", {"i": uuid_ok(c.params["id"])})
    if not row:
        raise ApiError(404, "not_found", "Приглашение не найдено или уже использовано")
    return {"ok": True}


# ---------------- сброс пароля директором ----------------
@route("POST", "/api/team/{id}/reset-link", roles=DIRECTOR)
async def reset_link(c: Ctx):
    await deny_in_demo(c, "сбрасывать пароли")
    uid = uuid_ok(c.params["id"])
    u = await c.s.one("SELECT id, name, active FROM users WHERE id = CAST(:i AS uuid)", {"i": uid})
    if not u:
        raise ApiError(404, "not_found", "Сотрудник не найден")
    if not u["active"]:
        raise ApiError(409, "inactive", "Сотрудник отключён — сначала включите его")
    if str(u["id"]) == str(c.user["id"]):
        raise ApiError(409, "self", "Свой пароль меняется в профиле: «Ещё» → «Сменить пароль»")
    # прежние ссылки сброса этого сотрудника больше не работают
    await c.s.run("UPDATE user_tokens SET revoked_at = now() WHERE kind = 'reset' AND user_id = CAST(:i AS uuid) "
                  "AND used_at IS NULL AND revoked_at IS NULL", {"i": uid})
    token = secrets.token_urlsafe(32)
    row = await c.s.one("""INSERT INTO user_tokens (tenant_id, kind, token_hash, user_id, created_by, expires_at)
        VALUES (CAST(:t AS uuid), 'reset', :h, CAST(:i AS uuid), CAST(:u AS uuid), now() + make_interval(hours => CAST(:hr AS text)::int))
        RETURNING expires_at""", {"t": c.tid, "h": _hash(token), "i": uid, "u": c.user["id"], "hr": RESET_HOURS})
    return 201, {"token": token, "path": f"/#reset/{token}", "expires_at": row["expires_at"], "name": u["name"]}


# ---------------- ссылка без входа ----------------
def _token(v) -> str:
    t = str(v or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{40,60}", t):
        raise ApiError(404, "bad_link", BAD_LINK)
    return t


async def _link_guard(c: Ctx) -> dict:
    keys = {"link_ip": limits.key(c.settings.jwt_secret, "link_ip", c.ip)}
    await limits.check(c.s, keys, LINK_RULES, "Слишком много попыток. Подождите несколько минут.")
    c.on_error.append(lambda: limits.record(c.db, keys.values()))  # неверная ссылка или ошибка — в счёт попыток
    return keys


@route("GET", "/api/auth/link/{token}", auth=False)
async def link_peek(c: Ctx):
    await _link_guard(c)
    r = await c.s.one("SELECT * FROM token_peek(:h)", {"h": _hash(_token(c.params["token"]))})
    if not r:
        raise ApiError(404, "bad_link", BAD_LINK)
    return {"kind": r["kind"], "role": r["role"], "studio": r["studio"], "name": r["user_name"] or "",
            "email": r["user_email"] or "", "expires_at": r["expires_at"]}


@route("POST", "/api/auth/join", auth=False)
async def link_join(c: Ctx):
    await _link_guard(c)
    token = _token(c.body.get("token"))
    name, email = str(c.body.get("name") or "").strip(), str(c.body.get("email") or "").strip().lower()
    errs = {}
    if not (1 <= len(name) <= 80):
        errs["name"] = "Имя от 1 до 80 символов"
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
        errs["email"] = "Введите почту, например name@mail.kz"
    if len(str(c.body.get("password") or "")) < 8:
        errs["password"] = "Минимум 8 символов"
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    pw = _password(c.body.get("password"))
    if not await c.s.one("SELECT 1 AS x FROM token_peek(:h) WHERE kind = 'invite'", {"h": _hash(token)}):
        raise ApiError(404, "bad_link", BAD_LINK)
    if await repo.auth_by_email(c.s, email):
        raise ApiError(409, "email_taken", "Эта почта уже зарегистрирована", {"email": "Эта почта уже зарегистрирована"})
    h = await asyncio.to_thread(hash_password, pw)
    r = await c.s.one("SELECT * FROM token_accept_invite(:h, :e, :n, :p)", {"h": _hash(token), "e": email, "n": name, "p": h})
    if not r:  # ссылку погасили между проверкой и записью
        raise ApiError(404, "bad_link", BAD_LINK)
    await c.s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": str(r["tenant_id"])})
    await repo.track(c.s, str(r["tenant_id"]), str(r["user_id"]), "invite_accepted", {"role": r["role"]})
    u = await repo.current_user(c.s, str(r["user_id"]))
    return 201, await _login_result(c, dict(u), await repo.tenant_info(c.s, str(r["tenant_id"])))


@route("POST", "/api/auth/reset", auth=False)
async def link_reset(c: Ctx):
    await _link_guard(c)
    token = _token(c.body.get("token"))
    pw = _password(c.body.get("password"))
    h = await asyncio.to_thread(hash_password, pw)
    r = await c.s.one("SELECT * FROM token_reset_password(:h, :p)", {"h": _hash(token), "p": h})
    if not r:
        raise ApiError(404, "bad_link", BAD_LINK)
    await c.s.run("SELECT set_config('app.tenant_id', :t, true)", {"t": str(r["tenant_id"])})
    await repo.track(c.s, str(r["tenant_id"]), str(r["user_id"]), "password_reset", {})
    u = await repo.current_user(c.s, str(r["user_id"]))
    return await _login_result(c, dict(u), await repo.tenant_info(c.s, str(r["tenant_id"])))


# ---------------- смена своего пароля ----------------
@route("POST", "/api/me/password", roles=ANY)
async def change_password(c: Ctx):
    await deny_in_demo(c, "менять пароль общего демо-входа")
    keys = {"pw_user": limits.key(c.settings.jwt_secret, "pw_user", str(c.user["id"]))}
    await limits.check(c.s, keys, PW_RULES, "Слишком много попыток. Подождите несколько минут.")
    new = _password(c.body.get("new"), "new")
    row = await c.s.one("SELECT pw_hash FROM users WHERE id = CAST(:i AS uuid)", {"i": c.user["id"]})
    if not await asyncio.to_thread(verify_password, str(c.body.get("old") or ""), row["pw_hash"]):
        c.on_error.append(lambda: limits.record(c.db, keys.values()))
        raise ApiError(422, "validation", "Текущий пароль указан неверно", {"old": "Неверный пароль"})
    if new == str(c.body.get("old") or ""):
        raise ApiError(422, "validation", "Новый пароль совпадает с текущим", {"new": "Придумайте другой"})
    h = await asyncio.to_thread(hash_password, new)
    await c.s.run("UPDATE users SET pw_hash = :h, pw_changed_at = now(), pw_ver = pw_ver + 1 WHERE id = CAST(:i AS uuid)",
                  {"h": h, "i": c.user["id"]})
    u = await repo.current_user(c.s, c.user["id"])
    return await _login_result(c, dict(u), await repo.tenant_info(c.s, c.tid))
