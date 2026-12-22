"""API финансового модуля: только для роли «директор»."""
from datetime import date, timedelta

from . import repo, repo_fin
from .domain import finance as fin
from .domain import experiments, rules
from .errors import ApiError, Conflict
from .handlers import Ctx, deny_in_demo, route, uuid_ok

DIRECTOR = ("director",)


def _month(c: Ctx, key="month") -> date:
    m = fin.parse_month(c.query.get(key) or c.body.get(key), c.today)
    if not m:
        raise ApiError(422, "validation", "Неверный месяц", {key: "Формат ГГГГ-ММ"})
    return m


def _day(v, c: Ctx, field="day") -> str:
    d = rules.parse_date(str(v or "")) if v else c.today
    if not d or abs((d - c.today).days) > 3660:
        raise ApiError(422, "validation", "Неверная дата", {field: "Выберите дату"})
    return d.isoformat()


async def _settings(c: Ctx) -> dict:
    return fin.merge_settings(await repo_fin.get_settings(c.s))


async def _pnl(c: Ctx, a: date, b: date) -> dict:
    rev = await repo_fin.revenue(c.s, a.isoformat(), b.isoformat())
    entries = await repo_fin.list_entries(c.s, a.isoformat(), b.isoformat(), limit=100000)
    p = fin.pnl(rev["revenue"], entries)
    p["orders"] = rev["orders"]
    p["avg_check"] = round(rev["revenue"] / rev["orders"]) if rev["orders"] else 0
    return p


# ---------------- справочники ----------------
@route("GET", "/api/fin/meta", roles=DIRECTOR)
async def fin_meta(c: Ctx):
    return {"expense_cats": fin.EXPENSE_CATS, "income_cats": fin.INCOME_CATS, "accounts": fin.ACCOUNTS, "regimes": fin.REGIMES,
            "non_pl": sorted(fin.NON_PL), "settings": await _settings(c), "defaults": fin.DEFAULT_SETTINGS, "month": c.today.strftime("%Y-%m")}


# ---------------- обзор ----------------
@route("GET", "/api/fin/overview", roles=DIRECTOR)
async def fin_overview(c: Ctx):
    m = _month(c)
    a, b = m, fin.month_end(m)
    pa = fin.add_months(m, -1)
    cur, prev = await _pnl(c, a, b), await _pnl(c, pa, fin.month_end(pa))
    by_day = {r["day"]: r for r in await repo_fin.revenue_by_day(c.s, a.isoformat(), b.isoformat())}
    days = [{"day": d, "revenue": by_day.get(d, {}).get("revenue", 0), "orders": by_day.get(d, {}).get("orders", 0)} for d in fin.days_between(a, b)]
    rec = await repo_fin.list_recurring(c.s, a.isoformat())
    pending_rec = [r for r in rec if r["active"] and not r["posted_id"]]
    pay = await repo_fin.payroll_month(c.s, a.isoformat())
    staff = [x for x in await repo_fin.list_staff(c.s) if x["active"]]
    st = await _settings(c)
    ha, hb = fin.period_bounds("half", c.today)
    half = await _pnl(c, ha, hb)
    tax_base = half["income"] if st["regime"] == "simplified" else half["profit"]
    tax_est = round(max(0, tax_base) * st["income_tax_rate"] / 100)
    return {
        "month": m.strftime("%Y-%m"), "label": fin.period_label("month", m), "pnl": cur, "prev": prev, "days": days,
        "channels": await repo_fin.revenue_by_channel(c.s, a.isoformat(), b.isoformat()),
        "pipeline": await repo_fin.pipeline(c.s, a.isoformat(), b.isoformat()),
        "unpaid": await repo_fin.unpaid_orders(c.s),
        "recurring": {"pending": len(pending_rec), "pending_sum": sum(r["amount"] for r in pending_rec)},
        "payroll": {"staff": len(staff), "accrued": len(pay), "paid": sum(1 for p in pay if p["status"] == "paid"),
                    "to_pay": sum(p["net"] for p in pay if p["status"] == "accrued")},
        "tax": {"label": fin.period_label("half", ha), "estimate": tax_est, "paid": await repo_fin.tax_paid(c.s, ha.isoformat())},
    }


# ---------------- операции ----------------
def _clean_entry(c: Ctx) -> dict:
    b, errs = c.body, {}
    kind = b.get("kind")
    if kind not in ("income", "expense"):
        errs["kind"] = "Доход или расход"
    cats = fin.INCOME_CATS if kind == "income" else fin.EXPENSE_CATS
    cat = b.get("category")
    if cat not in cats:
        errs["category"] = "Выберите категорию"
    amount = fin.parse_amount(b.get("amount"))
    if amount is None:
        errs["amount"] = "Сумма — число больше нуля"
    acc = b.get("account") or fin.ACCOUNTS[0]
    if acc not in fin.ACCOUNTS:
        errs["account"] = "Выберите счёт"
    note = str(b.get("note") or "").strip()
    if len(note) > 300:
        errs["note"] = "Максимум 300 символов"
    try:
        day = _day(b.get("day"), c)
    except ApiError as e:
        errs.update(e.fields)
        day = None
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    return {"kind": kind, "category": cat, "amount": amount, "account": acc, "note": note, "day": day}


@route("GET", "/api/fin/entries", roles=DIRECTOR)
async def fin_entries(c: Ctx):
    m = _month(c)
    kind = c.query.get("kind") or None
    if kind and kind not in ("income", "expense"):
        raise ApiError(422, "validation", "Неверный тип", {"kind": "income или expense"})
    rows = await repo_fin.list_entries(c.s, m.isoformat(), fin.month_end(m).isoformat(), kind, c.query.get("category") or None)
    return {"month": m.strftime("%Y-%m"), "label": fin.period_label("month", m), "entries": rows,
            "income": sum(r["amount"] for r in rows if r["kind"] == "income"),
            "expense": sum(r["amount"] for r in rows if r["kind"] == "expense")}


@route("POST", "/api/fin/entries", roles=DIRECTOR)
async def fin_entry_add(c: Ctx):
    f = _clean_entry(c)
    e = await repo_fin.add_entry(c.s, c.tid, c.user, **f, idem=experiments.form_id(c.body.get("idem")))
    return (200 if e.pop("repeat", False) else 201), {"entry": e}


@route("DELETE", "/api/fin/entries/{id}", roles=DIRECTOR)
async def fin_entry_delete(c: Ctx):
    e = await repo_fin.get_entry(c.s, uuid_ok(c.params["id"]))
    if not e:
        raise ApiError(404, "not_found", "Операция не найдена")
    if e["source"] == "payroll":
        raise ApiError(409, "payroll", "Это выплата зарплаты: она удаляется только вместе с отметкой о выплате в разделе «Зарплата»")
    await repo_fin.delete_entry(c.s, e["id"])
    return {"ok": True}


# ---------------- постоянные платежи ----------------
def _clean_recurring(c: Ctx, partial=False) -> dict:
    b, f, errs = c.body, {}, {}
    if "name" in b or not partial:
        n = str(b.get("name") or "").strip()
        if not 1 <= len(n) <= 80:
            errs["name"] = "Название от 1 до 80 символов"
        f["name"] = n
    if "category" in b or not partial:
        if b.get("category") not in fin.EXPENSE_CATS:
            errs["category"] = "Выберите категорию"
        f["category"] = b.get("category")
    if "amount" in b or not partial:
        f["amount"] = fin.parse_amount(b.get("amount"))
        if f["amount"] is None:
            errs["amount"] = "Сумма — число больше нуля"
    if "pay_day" in b or not partial:
        try:
            f["pay_day"] = int(b.get("pay_day") or 1)
            if not 1 <= f["pay_day"] <= 28:
                raise ValueError
        except Exception:
            errs["pay_day"] = "День от 1 до 28"
    if "account" in b or not partial:
        f["account"] = b.get("account") or "Расчётный счёт"
        if f["account"] not in fin.ACCOUNTS:
            errs["account"] = "Выберите счёт"
    if "active" in b:
        f["active"] = bool(b["active"])
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    return f


@route("GET", "/api/fin/recurring", roles=DIRECTOR)
async def fin_recurring(c: Ctx):
    m = _month(c)
    rows = await repo_fin.list_recurring(c.s, m.isoformat())
    return {"month": m.strftime("%Y-%m"), "label": fin.period_label("month", m), "items": rows,
            "total": sum(r["amount"] for r in rows if r["active"])}


@route("POST", "/api/fin/recurring", roles=DIRECTOR)
async def fin_recurring_add(c: Ctx):
    row = await repo_fin.add_recurring(c.s, c.tid, _clean_recurring(c))
    return 201, {"item": await repo_fin.get_recurring(c.s, row["id"])}


@route("PATCH", "/api/fin/recurring/{id}", roles=DIRECTOR)
async def fin_recurring_patch(c: Ctx):
    r = await repo_fin.get_recurring(c.s, uuid_ok(c.params["id"]))
    if not r:
        raise ApiError(404, "not_found", "Платёж не найден")
    await repo_fin.update_recurring(c.s, r["id"], _clean_recurring(c, partial=True))
    return {"item": await repo_fin.get_recurring(c.s, r["id"])}


async def _post_recurring(c: Ctx, r: dict, m: date):
    day = m.replace(day=r["pay_day"]).isoformat()
    try:
        return await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category=r["category"], amount=r["amount"], day=day,
                                        account=r["account"], note=f"{r['name']} за {fin.period_label('month', m).lower()}",
                                        source="recurring", ref_id=r["id"], ref_month=m.isoformat())
    except Conflict:
        raise ApiError(409, "posted", f"«{r['name']}» за этот месяц уже проведён")


@route("POST", "/api/fin/recurring/{id}/post", roles=DIRECTOR)
async def fin_recurring_post(c: Ctx):
    r = await repo_fin.get_recurring(c.s, uuid_ok(c.params["id"]))
    if not r:
        raise ApiError(404, "not_found", "Платёж не найден")
    return {"entry": await _post_recurring(c, r, _month(c))}


@route("POST", "/api/fin/recurring/post-all", roles=DIRECTOR)
async def fin_recurring_post_all(c: Ctx):
    m = _month(c)
    todo = [r for r in await repo_fin.list_recurring(c.s, m.isoformat()) if r["active"] and not r["posted_id"]]
    for r in todo:
        await _post_recurring(c, r, m)
    return {"posted": len(todo), "amount": sum(r["amount"] for r in todo)}


# ---------------- сотрудники ----------------
async def _clean_staff(c: Ctx, partial=False) -> dict:
    b, f, errs = c.body, {}, {}
    if "name" in b or not partial:
        n = str(b.get("name") or "").strip()
        if not 1 <= len(n) <= 80:
            errs["name"] = "Имя от 1 до 80 символов"
        f["name"] = n
    if "position" in b:
        f["position"] = str(b.get("position") or "").strip()[:60]
    if "salary" in b or not partial:
        f["salary"] = fin.parse_amount(b.get("salary") or 0, allow_zero=True, maximum=100_000_000)
        if f["salary"] is None:
            errs["salary"] = "Оклад — число от 0"
    if "percent" in b:
        try:
            f["percent"] = round(float(str(b.get("percent") or 0).replace(",", ".")), 2)
            if not 0 <= f["percent"] <= 100:
                raise ValueError
        except Exception:
            errs["percent"] = "Процент от 0 до 100"
    if "percent_base" in b:
        if b["percent_base"] not in ("all", "own"):
            errs["percent_base"] = "Выберите базу"
        f["percent_base"] = b["percent_base"]
    if "user_id" in b:
        uid = b.get("user_id") or None
        if uid:
            uuid_ok(uid)
            if not any(u["id"] == uid for u in await repo_fin.team_users(c.s)):
                errs["user_id"] = "Сотрудник не найден"
        f["user_id"] = uid
    if "active" in b:
        f["active"] = bool(b["active"])
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    return f


@route("GET", "/api/fin/staff", roles=DIRECTOR)
async def fin_staff(c: Ctx):
    return {"staff": await repo_fin.list_staff(c.s), "users": await repo_fin.team_users(c.s)}


@route("POST", "/api/fin/staff", roles=DIRECTOR)
async def fin_staff_add(c: Ctx):
    row = await repo_fin.add_staff(c.s, c.tid, await _clean_staff(c))
    return 201, {"staff": await repo_fin.get_staff(c.s, row["id"])}


@route("PATCH", "/api/fin/staff/{id}", roles=DIRECTOR)
async def fin_staff_patch(c: Ctx):
    st = await repo_fin.get_staff(c.s, uuid_ok(c.params["id"]))
    if not st:
        raise ApiError(404, "not_found", "Сотрудник не найден")
    await repo_fin.update_staff(c.s, st["id"], await _clean_staff(c, partial=True))
    return {"staff": await repo_fin.get_staff(c.s, st["id"])}


# ---------------- зарплата ----------------
async def _preview(c: Ctx, st: dict, m: date, settings: dict, extra=0, penalty=0, total_rev=None) -> dict:
    a, b = m.isoformat(), fin.month_end(m).isoformat()
    base_rev = 0
    if st["percent"]:
        if st["percent_base"] == "own" and st["user_id"]:
            base_rev = await repo_fin.own_revenue(c.s, st["user_id"], a, b)
        else:
            base_rev = total_rev if total_rev is not None else (await repo_fin.revenue(c.s, a, b))["revenue"]
    bonus = fin.bonus_amount(st["percent"], base_rev)
    calc = fin.calc_payroll(st["salary"], bonus, extra, penalty, settings)
    return {**calc, "base": st["salary"], "bonus": bonus, "bonus_base": base_rev, "extra": extra, "penalty": penalty}


@route("GET", "/api/fin/payroll", roles=DIRECTOR)
async def fin_payroll(c: Ctx):
    m = _month(c)
    settings = await _settings(c)
    saved = {p["staff_id"]: p for p in await repo_fin.payroll_month(c.s, m.isoformat())}
    total_rev = (await repo_fin.revenue(c.s, m.isoformat(), fin.month_end(m).isoformat()))["revenue"]
    rows = []
    for st in await repo_fin.list_staff(c.s):
        p = saved.get(st["id"])
        if p:
            emp = p["opvr"] + p["so"] + p["oosms"]
            rows.append({**p, "staff": st, "saved": True, "employer": emp, "withheld": p["opv"] + p["vosms"] + p["ipn"], "cost": p["gross"] + emp})
        elif st["active"]:
            pv = await _preview(c, st, m, settings, total_rev=total_rev)
            rows.append({**pv, "id": None, "staff_id": st["id"], "name": st["name"], "position": st["position"], "status": "draft", "staff": st, "saved": False, "note": ""})
    tot = {k: sum(r[k] for r in rows) for k in ("gross", "net", "withheld", "employer", "cost")}
    return {"month": m.strftime("%Y-%m"), "label": fin.period_label("month", m), "rows": rows, "totals": tot, "revenue": total_rev, "settings": settings}


@route("POST", "/api/fin/payroll/accrue", roles=DIRECTOR)
async def fin_payroll_accrue(c: Ctx):
    m = _month(c)
    items = c.body.get("items")
    if not isinstance(items, list) or not items or len(items) > 200:
        raise ApiError(422, "validation", "Нет сотрудников для начисления", {"items": "Пусто"})
    settings = await _settings(c)
    total_rev = (await repo_fin.revenue(c.s, m.isoformat(), fin.month_end(m).isoformat()))["revenue"]
    done, errs = 0, {}
    for it in items:
        sid = uuid_ok(str(it.get("staff_id") or ""))
        st = await repo_fin.get_staff(c.s, sid)
        if not st:
            raise ApiError(404, "not_found", "Сотрудник не найден")
        extra = fin.parse_amount(it.get("extra") or 0, allow_zero=True, maximum=100_000_000)
        penalty = fin.parse_amount(it.get("penalty") or 0, allow_zero=True, maximum=100_000_000)
        if extra is None or penalty is None:
            errs[sid] = "Премия и удержание — числа от 0"
            continue
        pv = await _preview(c, st, m, settings, extra, penalty, total_rev)
        row = await repo_fin.upsert_payroll(c.s, c.tid, m.isoformat(), st, pv, extra, penalty, str(it.get("note") or "")[:200])
        done += bool(row)
    if errs:
        raise ApiError(422, "validation", "Проверьте суммы", errs)
    return {"accrued": done}


@route("POST", "/api/fin/payroll/{id}/pay", roles=DIRECTOR)
async def fin_payroll_pay(c: Ctx):
    p = await repo_fin.get_payroll(c.s, uuid_ok(c.params["id"]), lock=True)
    if not p:
        raise ApiError(404, "not_found", "Начисление не найдено")
    if p["status"] == "paid":
        raise ApiError(409, "paid", "Зарплата уже выплачена")
    day = _day(c.body.get("day"), c)
    acc = c.body.get("account") or "Расчётный счёт"
    if acc not in fin.ACCOUNTS:
        raise ApiError(422, "validation", "Выберите счёт", {"account": "?"})
    m = date.fromisoformat(p["month"])
    label = fin.period_label("month", m).lower()
    common = dict(day=day, account=acc, source="payroll", ref_id=p["id"], ref_month=p["month"])
    if p["net"] > 0:
        await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category="Зарплата", amount=p["net"], note=f"{p['name']}: зарплата за {label}", **common)
    taxes = p["opv"] + p["vosms"] + p["ipn"] + p["opvr"] + p["so"] + p["oosms"]
    if taxes > 0:
        await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category="Налоги и взносы с ФОТ", amount=taxes,
                                 note=f"{p['name']}: ИПН, ОПВ, ВОСМС, СО, ООСМС, ОПВР за {label}", **common)
    await repo_fin.set_payroll_paid(c.s, p["id"])
    return {"payroll": await repo_fin.get_payroll(c.s, p["id"])}


@route("DELETE", "/api/fin/payroll/{id}", roles=DIRECTOR)
async def fin_payroll_delete(c: Ctx):
    p = await repo_fin.get_payroll(c.s, uuid_ok(c.params["id"]))
    if not p:
        raise ApiError(404, "not_found", "Начисление не найдено")
    if p["status"] == "paid":
        raise ApiError(409, "paid", "Выплаченную зарплату удалить нельзя")
    await repo_fin.delete_payroll(c.s, p["id"])
    return {"ok": True}


# ---------------- налоги ----------------
PERIODS = ("month", "quarter", "half", "year")


def _period(c: Ctx) -> tuple[str, date, date]:
    kind = c.query.get("period") or c.body.get("period") or "half"
    if kind not in PERIODS:
        raise ApiError(422, "validation", "Неверный период", {"period": "month, quarter, half, year"})
    ref = rules.parse_date(str(c.query.get("ref") or c.body.get("ref") or "")) or c.today
    a, b = fin.period_bounds(kind, ref)
    return kind, a, b


@route("GET", "/api/fin/taxes", roles=DIRECTOR)
async def fin_taxes(c: Ctx):
    kind, a, b = _period(c)
    st = await _settings(c)
    p = await _pnl(c, a, b)
    base = p["income"] if st["regime"] == "simplified" else max(0, p["profit"])
    tax = round(base * st["income_tax_rate"] / 100)
    paid = await repo_fin.tax_paid(c.s, a.isoformat())
    pay = await repo_fin.payroll_period(c.s, a.isoformat(), b.isoformat())
    pt = {k: sum(x[k] for x in pay) for k in ("gross", "opv", "vosms", "ipn", "opvr", "so", "oosms")}
    pt["total"] = sum(pt[k] for k in ("opv", "vosms", "ipn", "opvr", "so", "oosms"))
    pt["paid"] = sum(x["opv"] + x["vosms"] + x["ipn"] + x["opvr"] + x["so"] + x["oosms"] for x in pay if x["status"] == "paid")
    return {"period": kind, "start": a.isoformat(), "end": b.isoformat(), "label": fin.period_label(kind, a),
            "prev_ref": (a - timedelta(days=1)).isoformat(), "next_ref": (b + timedelta(days=1)).isoformat(),
            "regime": st["regime"], "regime_ru": fin.REGIMES[st["regime"]], "rate": st["income_tax_rate"],
            "base": base, "income": p["income"], "revenue": p["revenue"], "profit": p["profit"],
            "tax": tax, "paid": paid, "due": max(0, tax - paid), "payroll": pt, "deadlines": fin.tax_deadlines(kind, a, st["regime"]),
            "settings": st}


@route("POST", "/api/fin/taxes/pay", roles=DIRECTOR)
async def fin_taxes_pay(c: Ctx):
    kind, a, b = _period(c)
    amount = fin.parse_amount(c.body.get("amount"))
    if amount is None:
        raise ApiError(422, "validation", "Сумма — число больше нуля", {"amount": "Введите сумму"})
    acc = c.body.get("account") or "Расчётный счёт"
    if acc not in fin.ACCOUNTS:
        raise ApiError(422, "validation", "Выберите счёт", {"account": "?"})
    e = await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category="Налог с дохода", amount=amount, day=_day(c.body.get("day"), c),
                                 account=acc, note=f"Налог за {fin.period_label(kind, a).lower()}", source="tax", ref_month=a.isoformat(),
                                 idem=experiments.form_id(c.body.get("idem")))
    return (200 if e.pop("repeat", False) else 201), {"entry": e}


@route("PATCH", "/api/fin/settings", roles=DIRECTOR)
async def fin_settings_patch(c: Ctx):
    await deny_in_demo(c, "менять ставки налогов")
    clean, errs = fin.validate_settings(c.body)
    if errs:
        raise ApiError(422, "validation", "Проверьте выделенные поля", errs)
    if clean:
        await repo_fin.save_settings(c.s, c.tid, clean)
    return {"settings": await _settings(c)}


# ---------------- отчёты ----------------
@route("GET", "/api/fin/report", roles=DIRECTOR)
async def fin_report(c: Ctx):
    try:
        year = int(c.query.get("year") or c.today.year)
        if not 2000 <= year <= 2100:
            raise ValueError
    except Exception:
        raise ApiError(422, "validation", "Неверный год", {"year": "Например, 2026"})
    a, b = date(year, 1, 1), date(year, 12, 31)
    rev = {r["month"]: r for r in await repo_fin.revenue_by_month(c.s, a.isoformat(), b.isoformat())}
    ent: dict[str, list] = {}
    for e in await repo_fin.entries_by_month(c.s, a.isoformat(), b.isoformat()):
        ent.setdefault(e["month"], []).append(e)
    months = []
    for i in range(12):
        m = date(year, i + 1, 1)
        key = m.strftime("%Y-%m")
        p = fin.pnl(rev.get(key, {}).get("revenue", 0), ent.get(key, []))
        p.update(month=key, label=fin.period_label("month", m), orders=rev.get(key, {}).get("orders", 0), future=m > c.today)
        months.append(p)
    total = fin.pnl(sum(r["revenue"] for r in rev.values()), [e for v in ent.values() for e in v])
    total["orders"] = sum(r["orders"] for r in rev.values())
    return {"year": year, "months": months, "total": total, "channels": await repo_fin.revenue_by_channel(c.s, a.isoformat(), b.isoformat())}


@route("GET", "/api/fin/export", roles=DIRECTOR)
async def fin_export(c: Ctx):
    """Все операции за период (для выгрузки в CSV на клиенте)."""
    a = rules.parse_date(c.query.get("from") or "")
    b = rules.parse_date(c.query.get("to") or "")
    if not a or not b or a > b or (b - a).days > 1100:
        raise ApiError(422, "validation", "Неверный период", {"from": "ГГГГ-ММ-ДД"})
    return {"entries": await repo_fin.list_entries(c.s, a.isoformat(), b.isoformat(), limit=20000)}


# ---------------- закуп при приходе на склад ----------------
async def stock_purchase_total(c: Ctx, reason: str, positions: int, cost):
    """Сумма накладной целиком — один расход «Закуп цветов» (без суммы — расход не создаётся)."""
    amount = fin.parse_amount(cost) if cost not in (None, "", 0, "0") else None
    if cost not in (None, "", 0, "0") and amount is None:
        raise ApiError(422, "validation", "Сумма накладной — число больше нуля", {"cost": "Введите сумму"})
    if amount:
        await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category="Закуп цветов", amount=amount, day=c.today.isoformat(),
                                 account="Наличные", note=f"{reason}: {positions} поз.", source="stock")


async def stock_purchase(c: Ctx, item_name: str, qty: int, unit: str, cost):
    amount = fin.parse_amount(cost) if cost not in (None, "", 0, "0") else None
    if cost not in (None, "", 0, "0") and amount is None:
        raise ApiError(422, "validation", "Сумма закупа — число больше нуля", {"cost": "Введите сумму"})
    if amount:
        cat = "Закуп цветов" if unit == "шт" else "Упаковка и материалы"
        await repo_fin.add_entry(c.s, c.tid, c.user, kind="expense", category=cat, amount=amount, day=c.today.isoformat(),
                                 account="Наличные", note=f"Приход на склад: {item_name}, {qty} {unit}", source="stock")
