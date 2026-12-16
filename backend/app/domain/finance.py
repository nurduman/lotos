"""Финансы: чистая логика без БД — категории, настройки налогов, расчёт зарплаты, периоды, P&L."""
import calendar
import re
from datetime import date, timedelta

EXPENSE_CATS = [
    "Закуп цветов", "Упаковка и материалы", "Зарплата", "Налоги и взносы с ФОТ", "Налог с дохода", "Аренда",
    "Коммунальные услуги", "Реклама и маркетинг", "Доставка и такси", "Комиссии и эквайринг", "Связь и интернет",
    "Оборудование и ремонт", "Банк и обслуживание", "Прочие расходы", "Изъятие владельцем",
]
INCOME_CATS = ["Продажи вне CRM", "Возврат от поставщика", "Прочий доход", "Вложения владельца"]
ACCOUNTS = ["Наличные", "Kaspi", "Расчётный счёт"]
# Движения владельца — это не доход и не расход бизнеса: в прибыль не входят.
NON_PL = {"Вложения владельца", "Изъятие владельцем"}
# Группы расходов для отчёта о прибыли
PAYROLL_CATS = {"Зарплата", "Налоги и взносы с ФОТ"}
TAX_CATS = {"Налог с дохода"}

# Ставки по умолчанию — ориентир на 2026 год (РК). Студия может изменить их в разделе «Налоги».
DEFAULT_SETTINGS = {
    "regime": "simplified",       # simplified — упрощённая декларация (910), general — общеустановленный
    "income_tax_rate": 4.0,       # % от дохода (упрощёнка)
    "mrp": 4325,                  # МРП 2026
    "mzp": 85000,                 # МЗП 2026
    "opv": 10.0,                  # ОПВ, удерживается у сотрудника
    "vosms": 2.0,                 # ВОСМС, удерживается у сотрудника
    "ipn": 10.0,                  # ИПН
    "deduction_mrp": 30,          # стандартный вычет по ИПН, в МРП
    "so": 5.0,                    # социальные отчисления (работодатель)
    "oosms": 3.0,                 # ООСМС (работодатель)
    "opvr": 3.5,                  # ОПВР (работодатель)
}
SETTING_LIMITS = {
    "income_tax_rate": (0, 30), "mrp": (1, 100000), "mzp": (1, 10_000_000), "opv": (0, 30), "vosms": (0, 10), "ipn": (0, 30),
    "deduction_mrp": (0, 1000), "so": (0, 20), "oosms": (0, 20), "opvr": (0, 20),
}
REGIMES = {"simplified": "Упрощённая декларация (форма 910)", "general": "Общеустановленный режим"}


def merge_settings(stored: dict | None) -> dict:
    out = dict(DEFAULT_SETTINGS)
    for k, v in (stored or {}).items():
        if k in out:
            out[k] = v
    return out


def validate_settings(data: dict) -> tuple[dict, dict]:
    clean, errors = {}, {}
    if "regime" in data:
        if data["regime"] not in REGIMES:
            errors["regime"] = "Выберите режим"
        else:
            clean["regime"] = data["regime"]
    for k, (lo, hi) in SETTING_LIMITS.items():
        if k not in data or data[k] in (None, ""):
            continue
        try:
            v = float(str(data[k]).replace(",", ".").replace(" ", ""))
            if not (lo <= v <= hi):
                raise ValueError
            clean[k] = int(v) if k in ("mrp", "mzp", "deduction_mrp") else round(v, 2)
        except Exception:
            errors[k] = f"Число от {lo} до {hi}"
    return clean, errors


# ---------------- суммы и даты ----------------
def parse_amount(v, allow_zero=False, maximum=1_000_000_000) -> int | None:
    try:
        s = re.sub(r"[\s ₸]", "", str(v)).replace(",", ".")
        n = round(float(s))
        if n < 0 or n > maximum or (n == 0 and not allow_zero):
            return None
        return n
    except Exception:
        return None


def parse_month(s: str | None, today: date) -> date | None:
    """'2026-12' -> date(2026, 12, 1). Пусто — текущий месяц."""
    if not s:
        return today.replace(day=1)
    m = re.fullmatch(r"(\d{4})-(\d{2})", s.strip())
    if not m or not (1 <= int(m.group(2)) <= 12) or not (2000 <= int(m.group(1)) <= 2100):
        return None
    return date(int(m.group(1)), int(m.group(2)), 1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def period_bounds(kind: str, ref: date) -> tuple[date, date]:
    """Границы периода, содержащего ref: month | quarter | half | year."""
    if kind == "month":
        a = ref.replace(day=1)
        return a, month_end(a)
    if kind == "quarter":
        a = date(ref.year, (ref.month - 1) // 3 * 3 + 1, 1)
        return a, month_end(add_months(a, 2))
    if kind == "half":
        a = date(ref.year, 1 if ref.month <= 6 else 7, 1)
        return a, month_end(add_months(a, 5))
    if kind == "year":
        return date(ref.year, 1, 1), date(ref.year, 12, 31)
    raise ValueError(kind)


def period_label(kind: str, a: date) -> str:
    months = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
    if kind == "month":
        return f"{months[a.month - 1].capitalize()} {a.year}"
    if kind == "quarter":
        return f"{(a.month - 1) // 3 + 1} квартал {a.year}"
    if kind == "half":
        return f"{1 if a.month <= 6 else 2} полугодие {a.year}"
    return f"{a.year} год"


def tax_deadlines(kind: str, a: date, regime: str) -> list[str]:
    """Ориентировочные сроки (проверяйте с бухгалтером)."""
    nxt = add_months(a, 1 if kind == "month" else 3 if kind == "quarter" else 6 if kind == "half" else 12)
    out = ["Налоги и взносы с зарплаты (ИПН, ОПВ, ВОСМС, СО, ООСМС, ОПВР) — до 25 числа месяца, следующего за месяцем выплаты"]
    if regime == "simplified":
        if kind == "half":
            out.insert(0, f"Форма 910 за {period_label('half', a)}: сдать до 15.{nxt.month + 1:02d}.{nxt.year}, оплатить до 25.{nxt.month + 1:02d}.{nxt.year}")
        else:
            out.insert(0, "Упрощённая декларация (форма 910) сдаётся за полугодие: до 15 августа и до 15 февраля, оплата до 25-го числа")
    else:
        out.insert(0, "Общеустановленный режим: КПН/ИПН, НДС и социальный налог считает бухгалтер; здесь — оценка по ставке от дохода")
    return out


# ---------------- зарплата ----------------
def calc_payroll(base: int, bonus: int, extra: int, penalty: int, st: dict) -> dict:
    """Начисление по одному сотруднику. Округление до тенге."""
    gross = max(0, int(base) + int(bonus) + int(extra) - int(penalty))
    mzp = st["mzp"]
    opv = round(min(gross, 50 * mzp) * st["opv"] / 100)
    vosms = round(min(gross, 20 * mzp) * st["vosms"] / 100)
    ipn_base = max(0, gross - opv - vosms - st["deduction_mrp"] * st["mrp"])
    ipn = round(ipn_base * st["ipn"] / 100)
    net = gross - opv - vosms - ipn
    opvr = round(min(gross, 50 * mzp) * st["opvr"] / 100)
    so = round(max(0, min(gross - opv, 7 * mzp)) * st["so"] / 100)
    oosms = round(min(gross, 40 * mzp) * st["oosms"] / 100)
    return {"gross": gross, "opv": opv, "vosms": vosms, "ipn": ipn, "net": net,
            "opvr": opvr, "so": so, "oosms": oosms, "employer": opvr + so + oosms,
            "withheld": opv + vosms + ipn, "cost": gross + opvr + so + oosms}


def bonus_amount(percent: float, revenue_base: int) -> int:
    return round(revenue_base * float(percent or 0) / 100)


# ---------------- отчёт о прибыли ----------------
def pnl(revenue: int, entries: list[dict]) -> dict:
    """revenue — выручка по выполненным заказам; entries — [{kind, category, amount}] за тот же период."""
    other_income = sum(e["amount"] for e in entries if e["kind"] == "income" and e["category"] not in NON_PL)
    exp = [e for e in entries if e["kind"] == "expense" and e["category"] not in NON_PL]
    by_cat: dict[str, int] = {}
    for e in exp:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + e["amount"]
    expenses = sum(by_cat.values())
    payroll = sum(v for k, v in by_cat.items() if k in PAYROLL_CATS)
    taxes = sum(v for k, v in by_cat.items() if k in TAX_CATS)
    purchases = by_cat.get("Закуп цветов", 0) + by_cat.get("Упаковка и материалы", 0)
    income = revenue + other_income
    gross_profit = income - purchases
    profit = income - expenses
    owner_in = sum(e["amount"] for e in entries if e["kind"] == "income" and e["category"] == "Вложения владельца")
    owner_out = sum(e["amount"] for e in entries if e["kind"] == "expense" and e["category"] == "Изъятие владельцем")
    return {
        "revenue": revenue, "other_income": other_income, "income": income,
        "purchases": purchases, "gross_profit": gross_profit, "payroll": payroll, "taxes": taxes,
        "other_expenses": expenses - payroll - taxes - purchases, "expenses": expenses, "profit": profit,
        "margin": round(profit * 100 / income, 1) if income else 0.0,
        "by_category": sorted(({"category": k, "amount": v} for k, v in by_cat.items()), key=lambda x: -x["amount"]),
        "owner_in": owner_in, "owner_out": owner_out,
    }


def days_between(a: date, b: date) -> list[str]:
    out, d = [], a
    while d <= b:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out
