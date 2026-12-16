"""Чистая бизнес-логика без БД и HTTP: нормализация, валидация, diff, дубликаты."""
import re
from datetime import date, datetime

CHANNELS = ["Instagram", "WhatsApp", "Telegram", "Телефон", "Kaspi", "Flowwow", "Магазин"]
PAYS = ["Не оплачено", "Предоплата", "Оплачено"]
STATUSES = ["new", "assembling", "ready", "delivery", "done", "cancelled"]
STATUS_RU = {"new": "Принят", "assembling": "Сборка", "ready": "Собран", "delivery": "Доставка", "done": "Выполнен", "cancelled": "Отменён"}
OPEN_STATUSES = ("new", "assembling", "ready", "delivery")

LABELS = {
    "name": "Клиент", "phone": "Телефон", "addr": "Адрес", "due_date": "Дата", "due_time": "Время",
    "items": "Состав", "pack": "Упаковка", "card": "Открытка", "comment": "Комментарий",
    "channel": "Канал", "pay": "Оплата", "price": "Сумма",
}
TRACKED = list(LABELS)
# какие изменения важны флористу (остальное — внутренние)
FLORIST_FIELDS = {"due_date", "due_time", "items", "pack", "card", "comment"}

MAXLEN = {"name": 120, "addr": 200, "items": 300, "pack": 60, "card": 300, "comment": 300}


def normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        return "+7" + digits[1:]
    if len(digits) == 10:
        return "+7" + digits
    return None


def parse_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except Exception:
        return None


def parse_time(raw: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (raw or "").strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


def validate_order(data: dict, today: date, require_all: bool = True, allow_past: bool = False) -> tuple[dict, dict]:
    """Возвращает (чистые поля, ошибки по полям). Ошибки — на русском, для показа пользователю."""
    clean: dict = {}
    errors: dict = {}

    def has(k):
        return k in data and data[k] is not None

    for k in ("name", "addr", "items"):
        if has(k) or require_all:
            v = str(data.get(k) or "").strip()
            if not v:
                errors[k] = {"name": "Укажите имя клиента", "addr": "Укажите адрес доставки", "items": "Укажите состав букета"}[k]
            elif len(v) > MAXLEN[k]:
                errors[k] = f"Слишком длинно (максимум {MAXLEN[k]} символов)"
            else:
                clean[k] = v
    for k in ("pack", "card", "comment"):
        if has(k):
            v = str(data[k]).strip()
            if len(v) > MAXLEN[k]:
                errors[k] = f"Слишком длинно (максимум {MAXLEN[k]} символов)"
            else:
                clean[k] = v
    if has("phone") or require_all:
        ph = normalize_phone(str(data.get("phone") or ""))
        if not ph:
            errors["phone"] = "Введите телефон полностью, например +7 700 123 45 67"
        else:
            clean["phone"] = ph
    if has("due_date") or require_all:
        d = parse_date(str(data.get("due_date") or ""))
        if not d:
            errors["due_date"] = "Выберите дату"
        elif d < today and not allow_past:
            errors["due_date"] = "Дата уже прошла"
        elif (d - today).days > 366:
            errors["due_date"] = "Слишком далёкая дата"
        else:
            clean["due_date"] = d.isoformat()
    if has("due_time") or require_all:
        t = parse_time(str(data.get("due_time") or ""))
        if not t:
            errors["due_time"] = "Укажите время, например 15:30"
        else:
            clean["due_time"] = t
    if has("channel"):
        if data["channel"] not in CHANNELS:
            errors["channel"] = "Неизвестный канал"
        else:
            clean["channel"] = data["channel"]
    if has("pay"):
        if data["pay"] not in PAYS:
            errors["pay"] = "Неизвестный статус оплаты"
        else:
            clean["pay"] = data["pay"]
    if has("price"):
        try:
            p = int(str(data["price"]).replace(" ", "") or 0)
            if p < 0 or p > 100_000_000:
                raise ValueError
            clean["price"] = p
        except Exception:
            errors["price"] = "Сумма — целое число в тенге"
    return clean, errors


def _norm(v) -> str:
    return str(v if v is not None else "").strip()


def diff_order(old: dict, new: dict) -> list[dict]:
    """Список изменений для журнала. old — строка заказа из БД, new — валидированные поля."""
    out = []
    for f in TRACKED:
        if f not in new:
            continue
        a, b = _norm(old.get(f)), _norm(new[f])
        if a != b:
            out.append({"field": f, "label": LABELS[f], "was": a, "now": b})
    return out


def norm_addr(a: str) -> str:
    a = (a or "").lower().replace("ё", "е")
    a = re.sub(r"\b(улица|ул|проспект|пр-т|пр|мкр|микрорайон|дом|д|квартира|кв|кабинет|офис)\b\.?", " ", a)
    return re.sub(r"[^a-zа-я0-9]+", "", a)


def minutes(t: str) -> int:
    h, m = t.split(":")[:2]
    return int(h) * 60 + int(m)


def find_duplicates(candidate: dict, same_day_orders: list[dict], window_min: int = 90) -> list[dict]:
    """Похожий открытый заказ на ту же дату: тот же телефон или тот же адрес, время ±window_min."""
    out = []
    ca, cp = norm_addr(candidate.get("addr", "")), candidate.get("phone", "")
    ct = parse_time(candidate.get("due_time", ""))
    for o in same_day_orders:
        if o["status"] not in OPEN_STATUSES:
            continue
        same_addr = ca and norm_addr(o["addr"]) == ca
        same_phone = cp and o["phone"] == cp
        if not (same_addr or same_phone):
            continue
        if ct and abs(minutes(o["due_time"]) - minutes(ct)) > window_min:
            continue
        out.append(o)
    return out


# ---------------- разбор сообщения клиента ----------------
_FLOWERS = {"роз": "Розы", "пион": "Пионы", "тюльпан": "Тюльпаны", "хризантем": "Хризантемы", "гербер": "Герберы",
            "лили": "Лилии", "орхиде": "Орхидеи", "гортензи": "Гортензии", "ромашк": "Ромашки", "эустом": "Эустомы"}
_ADJ = {"красн": "красные", "бел": "белые", "розов": "розовые", "жёлт": "жёлтые", "желт": "жёлтые",
        "оранжев": "оранжевые", "фиолетов": "фиолетовые", "сиреневы": "сиреневые", "кремов": "кремовые", "персиков": "персиковые"}
_MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6, "июл": 7, "август": 8,
           "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}

_FL_RE = re.compile(
    r"(\d{1,3})\s*(?:(красн\w*|бел\w*|розов\w*|жёлт\w*|желт\w*|оранжев\w*|фиолетов\w*|сиреневы\w*|кремов\w*|персиков\w*)\s+)?"
    r"(роз|пион|тюльпан|хризантем|гербер|лили|орхиде|гортензи|ромашк|эустом)\w*", re.I)
_ADDR_RE = re.compile(
    r"(?<![а-яё])((?:ул\.|улица|пр\.|пр-т|проспект|мкр\.?|микрорайон)\s*[^\n]*?)(?=\.\s+(?-i:[А-ЯЁA-Z«\"])|[!?\n]|$)", re.I)


def _cut_addr(a: str) -> str:
    a = re.sub(r"\s+(?:на|к|в)\s+\d{1,2}[:.]\d{2}.*$", "", a)
    a = re.sub(r"\s+(?:на|к)\s+(?:сегодня|завтра|послезавтра).*$", "", a, flags=re.I)
    return a.strip(" ,.")


def parse_message(text: str, today: date) -> dict:
    """Достаёт поля заказа из текста клиента. tags: chat — взято из переписки, check — проверить глазами."""
    r: dict = {}
    tags: dict = {}
    parts = []
    for m in _FL_RE.finditer(text):
        adj = None
        if m.group(2):
            low = m.group(2).lower()
            adj = next((v for k, v in _ADJ.items() if low.startswith(k)), None)
        fl = next(v for k, v in _FLOWERS.items() if m.group(3).lower().startswith(k))
        parts.append(f"{fl}{' ' + adj if adj else ''}, {int(m.group(1))} шт.")
    if parts:
        r["items"], tags["items"] = "; ".join(parts), "chat"
    a = _ADDR_RE.search(text)
    if a:
        addr = _cut_addr(a.group(1))
        if len(addr) > 4:
            r["addr"], tags["addr"] = addr, "chat"
    times = re.findall(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", text)
    valid = [(h, m) for h, m in times if int(h) < 24 and int(m) < 60]
    if valid:
        r["due_time"], tags["due_time"] = f"{int(valid[0][0]):02d}:{valid[0][1]}", "chat" if len(valid) == 1 else "check"
    else:
        m = re.search(r"(?<![а-яё\d])(?:к|в)\s+(\d{1,2})(?:\s*(?:ч|час\w*))?(?![\d:.])", text, re.I)
        if m and 0 <= int(m.group(1)) < 24:
            r["due_time"], tags["due_time"] = f"{int(m.group(1)):02d}:00", "check"
    d = None
    low = text.lower()
    if "послезавтра" in low:
        d = today.toordinal() + 2
    elif "завтра" in low:
        d = today.toordinal() + 1
    elif "сегодня" in low:
        d = today.toordinal()
    if d:
        r["due_date"], tags["due_date"] = date.fromordinal(d).isoformat(), "check"
    else:
        m = re.search(r"(?<!\d)(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?!\d)", text)
        mm = re.search(r"(?<!\d)(\d{1,2})\s+(январ|феврал|март|апрел|мая|июн|июл|август|сентябр|октябр|ноябр|декабр)\w*", low)
        try:
            if m and not re.search(r"\d{1,2}:\d{2}", m.group(0)):
                day, mon = int(m.group(1)), int(m.group(2))
                yr = int(m.group(3)) if m.group(3) else today.year
                yr += 2000 if yr < 100 else 0
                dt = date(yr, mon, day)
                if not m.group(3) and dt < today:
                    dt = date(yr + 1, mon, day)
                r["due_date"], tags["due_date"] = dt.isoformat(), "check"
            elif mm:
                mon = next(v for k, v in _MONTHS.items() if mm.group(2).startswith(k))
                dt = date(today.year, mon, int(mm.group(1)))
                if dt < today:
                    dt = date(today.year + 1, mon, int(mm.group(1)))
                r["due_date"], tags["due_date"] = dt.isoformat(), "check"
        except ValueError:
            pass
    c = re.search(r"«([^»]+)»", text)
    if c:
        r["card"], tags["card"] = c.group(1).strip()[:300], "chat"
    if re.search(r"крафт", text, re.I):
        r["pack"], tags["pack"] = "Крафт", "check"
    elif re.search(r"бел\w*\s+упаков|упаков\w*\s+бел", text, re.I):
        r["pack"], tags["pack"] = "Белая", "check"
    p = re.search(r"(?:\+7|8|7)[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text)
    if p:
        ph = normalize_phone(p.group(0))
        if ph:
            r["phone"], tags["phone"] = ph, "chat"
    # имя из «меня зовут X» / «это X»
    n = re.search(r"(?:меня зовут|это)\s+([А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ]\.)?)", text)
    if n:
        r["name"], tags["name"] = n.group(1), "check"
    required = ["name", "phone", "addr", "due_date", "due_time", "items"]
    return {"fields": r, "tags": tags, "missing": [k for k in required if k not in r]}
