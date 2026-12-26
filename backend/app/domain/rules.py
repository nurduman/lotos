"""Чистая бизнес-логика без БД и HTTP: нормализация, валидация, diff, дубликаты."""
import re
from datetime import date, datetime
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

CHANNELS = ["Instagram", "WhatsApp", "Telegram", "Телефон", "Kaspi", "Flowwow", "Магазин"]
# Каналы, которые студия может добавить к своему списку одним нажатием (сам список студия правит в настройках)
CHANNEL_SUGGEST = ["Wolt", "Glovo", "2GIS", "Сайт", "TikTok", "Facebook", "Яндекс Еда", "Рекомендация"]
MAX_CHANNELS = 30
PAYS = ["Не оплачено", "Предоплата", "Оплачено"]
PAY_METHODS = ["Kaspi", "Наличные", "Карта", "Перевод"]
DELIVERY = {"delivery": "Доставка", "pickup": "Самовывоз"}
STATUSES = ["new", "assembling", "ready", "delivery", "done", "cancelled"]
STATUS_RU = {"new": "Принят", "assembling": "Сборка", "ready": "Собран", "delivery": "Доставка", "done": "Выполнен", "cancelled": "Отменён"}
OPEN_STATUSES = ("new", "assembling", "ready", "delivery")

# name/phone — заказчик (кто заказал и платит); recipient_* — получатель букета (пусто — сам заказчик)
LABELS = {
    "name": "Заказчик", "phone": "Телефон заказчика", "recipient_name": "Получатель", "recipient_phone": "Телефон получателя",
    "delivery": "Получение", "addr": "Адрес", "due_date": "Дата", "due_time": "Время",
    "items": "Состав", "pack": "Упаковка", "pack_price": "Упаковка, ₸", "svc": "Услуги", "services": "Комментарий к услугам", "card": "Открытка", "comment": "Комментарий",
    "lines": "Цветы и материалы", "channel": "Канал", "price": "Сумма", "paid": "Внесено", "pay": "Оплата", "pay_method": "Способ оплаты",
    "bonus_used": "Оплачено бонусами",
}
TRACKED = list(LABELS)
# какие изменения важны флористу (остальное — внутренние)
# изменения только этих полей — «оплата», а не правка заказа: флористу не важны и не делают заказ «изменённым»
PAYMENT_FIELDS = {"paid", "pay", "pay_method", "bonus_used"}
FLORIST_FIELDS = {"due_date", "due_time", "items", "lines", "svc", "pack", "card", "comment", "delivery", "recipient_name"}

# Структурированный адрес доставки: из частей сервер собирает строку addr (её видят поиск, дубли, курьер и WhatsApp)
CITIES = {"Алматы": (76.9286, 43.2567), "Астана": (71.4704, 51.1605)}  # центр города: точка поиска подсказок 2GIS
ADDR_KINDS = {"flat": "Квартира", "house": "Частный дом", "office": "Офис", "other": "Другое"}
ADDR_PARTS = {"city": 40, "street": 120, "house": 20, "entrance": 10, "floor": 10, "apt": 20, "intercom": 20, "kind": 10}

MAXLEN = {"name": 120, "recipient_name": 120, "addr": 200, "items": 300, "pack": 60, "services": 200, "card": 500, "comment": 300}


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
    """«15:30», «15.30», «1530», «930», «18» → «ЧЧ:ММ». Так время набирают цифрами с телефонной клавиатуры."""
    raw = (raw or "").strip()
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", raw)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
    elif re.fullmatch(r"\d{1,2}", raw):
        h, mi = int(raw), 0
    elif re.fullmatch(r"\d{3,4}", raw):
        h, mi = int(raw[:-2]), int(raw[-2:])
    else:
        return None
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


def validate_order(data: dict, today: date, require_all: bool = True, allow_past: bool = False,
                   channels: list[str] | None = None) -> tuple[dict, dict]:
    """Возвращает (чистые поля, ошибки по полям). Ошибки — на русском, для показа пользователю.
    channels — список каналов студии (по умолчанию CHANNELS). Строки состава (lines) проверяются здесь только
    по форме; что позиции есть на складе, проверяет обработчик (resolve_lines)."""
    clean: dict = {}
    errors: dict = {}

    def has(k):
        return k in data and data[k] is not None

    if has("delivery"):
        if data["delivery"] not in DELIVERY:
            errors["delivery"] = "Выберите доставку или самовывоз"
        else:
            clean["delivery"] = data["delivery"]
    pickup = clean.get("delivery") == "pickup"
    if has("lines"):
        lines, err = parse_lines(data["lines"])
        if err:
            errors["lines"] = err
        else:
            clean["lines"] = lines
    if has("svc"):
        svc, err = parse_svc(data["svc"])
        if err:
            errors["svc"] = err
        else:
            clean["svc"] = svc
    has_lines = bool(clean.get("lines"))
    if has("addr_parts") and not pickup:
        parts, err = parse_addr_parts(data["addr_parts"])
        if err:
            errors.update(err)
        elif parts:
            clean["addr_parts"] = parts
            data = {**data, "addr": compose_addr(parts)}  # строка адреса всегда из частей, если они есть
    if pickup and (has("addr_parts") or has("addr")):
        clean["addr_parts"] = {}
    for k in ("name", "addr", "items"):
        if has(k) or require_all:
            v = str(data.get(k) or "").strip()
            if not v and k == "addr" and pickup:
                clean[k] = ""  # самовывоз: адрес не нужен
            elif not v and k == "addr" and any(e.startswith("addr_") for e in errors):
                pass  # ошибка уже показана у нужной части адреса
            elif not v and k == "items" and has_lines:
                clean[k] = ""  # состав выбран из склада, описание необязательно
            elif not v:
                errors[k] = {"name": "Укажите имя заказчика", "addr": "Укажите адрес доставки", "items": "Укажите состав букета"}[k]
            elif len(v) > MAXLEN[k]:
                errors[k] = f"Слишком длинно (максимум {MAXLEN[k]} символов)"
            else:
                clean[k] = v
    for k in ("recipient_name", "pack", "services", "card", "comment"):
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
    if has("recipient_phone"):
        raw = str(data["recipient_phone"]).strip()
        if not raw:
            clean["recipient_phone"] = ""
        else:
            ph = normalize_phone(raw)
            if not ph:
                errors["recipient_phone"] = "Введите телефон получателя полностью или оставьте поле пустым"
            else:
                clean["recipient_phone"] = ph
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
        if data["channel"] not in (channels or CHANNELS):
            errors["channel"] = "Неизвестный канал"
        else:
            clean["channel"] = data["channel"]
    if has("pay"):
        if data["pay"] not in PAYS:
            errors["pay"] = "Неизвестный статус оплаты"
        else:
            clean["pay"] = data["pay"]
    if has("pay_method"):
        if data["pay_method"] not in PAY_METHODS and data["pay_method"] != "":
            errors["pay_method"] = "Неизвестный способ оплаты"
        else:
            clean["pay_method"] = data["pay_method"]
    for k, msg in (("price", "Сумма — целое число в тенге"), ("paid", "Внесённая сумма — целое число в тенге"),
                   ("pack_price", "Упаковка — целое число в тенге")):
        if has(k):
            try:
                p = int(str(data[k]).replace(" ", "").replace("\u00a0", "") or 0)
                if p < 0 or p > (1_000_000 if k == "pack_price" else 100_000_000):
                    raise ValueError
                clean[k] = p
            except Exception:
                errors[k] = msg
    return clean, errors


def pay_status(price: int, paid: int) -> str:
    """Статус оплаты выводится из суммы заказа и внесённых денег — его нельзя выставить «на глаз»."""
    if paid <= 0:
        return "Не оплачено"
    if paid < price:
        return "Предоплата"
    return "Оплачено"


def settle_payment(clean: dict, old: dict | None = None) -> dict:
    """Дополняет clean полями paid и pay, если менялись сумма, внесённое или (у старых клиентов API) статус оплаты.
    Возвращает ошибки по полям. old — текущий заказ при правке."""
    old = old or {}
    if not ({"price", "paid", "pay"} & clean.keys()):
        return {}
    price = clean.get("price", old.get("price") or 0)
    explicit = "paid" in clean
    if explicit:
        paid = clean["paid"]
    elif clean.get("pay") == "Оплачено":
        paid = price
    elif clean.get("pay") == "Не оплачено":
        paid = 0
    else:
        paid = old.get("paid") or 0
    if paid > price:
        return {"paid": "Внесено больше суммы заказа"}
    clean["paid"] = paid
    # «Предоплата» без суммы (старый клиент API или старый заказ) сохраняем как есть, пока не указана сумма
    legacy_prepay = not explicit and paid == 0 and clean.get("pay", old.get("pay")) == "Предоплата"
    clean["pay"] = "Предоплата" if legacy_prepay else pay_status(price, paid)
    return {}


def parse_addr_parts(raw) -> tuple[dict, dict]:
    """Части адреса из формы. Пустой объект — адрес введён одной строкой (старые клиенты API, Kaspi, разбор чата).
    Ошибки — по ключам addr_<часть>, чтобы форма подсветила нужное поле."""
    if raw in (None, "", {}):
        return {}, {}
    if not isinstance(raw, dict) or set(raw) - set(ADDR_PARTS):
        return {}, {"addr": "Неверный адрес"}
    parts, errors = {}, {}
    for k, mx in ADDR_PARTS.items():
        v = re.sub(r"\s+", " ", str(raw.get(k) or "")).strip()
        if len(v) > mx:
            errors["addr_" + k] = f"Слишком длинно (максимум {mx} символов)"
        elif v:
            parts[k] = v
    if not parts:
        return {}, {}
    if parts.get("kind", "flat") not in ADDR_KINDS:
        errors["addr_kind"] = "Выберите тип здания"
    if not parts.get("street"):
        errors["addr_street"] = "Укажите улицу или микрорайон"
    if not parts.get("house"):
        errors["addr_house"] = "Укажите номер дома"
    return ({} if errors else parts), errors


def compose_addr(p: dict) -> str:
    """«Алматы, ул. Абая, 10, подъезд 2, этаж 5, кв. 12, домофон 12К» — одна строка для курьера и поиска."""
    kind = p.get("kind", "flat")
    out = [p.get("city", ""), p.get("street", ""), p.get("house", "")]
    if kind == "house":
        out.append("частный дом")
    if p.get("entrance"):
        out.append(f"подъезд {p['entrance']}")
    if p.get("floor"):
        out.append(f"этаж {p['floor']}")
    if p.get("apt"):
        out.append(("офис " if kind == "office" else "кв. ") + p["apt"])
    if p.get("intercom"):
        out.append(f"домофон {p['intercom']}")
    return ", ".join(x for x in out if x)[: MAXLEN["addr"]]


def parse_lines(raw) -> tuple[list[dict], str | None]:
    """Строки состава из формы: [{item_id, qty}]. Одна позиция — одна строка (повторы складываются)."""
    if not isinstance(raw, list):
        return [], "Неверный состав"
    if len(raw) > 30:
        return [], "Не больше 30 позиций"
    out: dict[str, int] = {}
    for x in raw:
        if not isinstance(x, dict):
            return [], "Неверный состав"
        iid = str(x.get("item_id") or "")
        if not re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", iid):
            return [], "Выберите позицию со склада"
        try:
            q = int(x.get("qty"))
        except (TypeError, ValueError):
            return [], "Количество — целое число"
        if not 1 <= q <= 999:
            return [], "Количество от 1 до 999"
        out[iid.lower()] = out.get(iid.lower(), 0) + q
    if any(q > 999 for q in out.values()):
        return [], "Количество от 1 до 999"
    return [{"item_id": k, "qty": q} for k, q in out.items()], None


def parse_svc(raw) -> tuple[list[dict], str | None]:
    """Услуги из формы: [{service_id, qty}], повторы складываются; не больше 20 строк, количество 1–99."""
    if not isinstance(raw, list):
        return [], "Неверный список услуг"
    if len(raw) > 20:
        return [], "Не больше 20 услуг"
    out: dict[str, int] = {}
    for x in raw:
        sid = str((x or {}).get("service_id") or "") if isinstance(x, dict) else ""
        if not re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", sid):
            return [], "Выберите услугу из списка"
        try:
            q = int(x.get("qty"))
        except (TypeError, ValueError):
            return [], "Количество — целое число"
        out[sid.lower()] = out.get(sid.lower(), 0) + q
    if any(not 1 <= q <= 99 for q in out.values()):
        return [], "Количество услуги от 1 до 99"
    return [{"service_id": k, "qty": q} for k, q in out.items()], None


def svc_total(svc) -> int:
    """Сумма услуг заказа по ценам, зафиксированным при сохранении (тенге, целое)."""
    return sum(int(x.get("price") or 0) * int(x.get("qty") or 0) for x in (svc or []))


def lines_text(lines) -> str:
    """«Розы красные × 5 шт, Лента × 1 рул» — для журнала изменений, поиска и флориста."""
    return ", ".join(f"{x.get('name', '?')} × {x.get('qty')} {x.get('unit', '')}".strip() for x in (lines or []))


def lines_total(lines) -> int:
    """Цена букета по цветам: цены склада, зафиксированные при сохранении заказа (тенге, целое).
    Материалы (упаковка, лента, коробка) списываются со склада, но в цену не входят — решение владельца студии."""
    return sum(int(x.get("price") or 0) * int(x.get("qty") or 0) for x in (lines or []) if x.get("kind") != "material")


PACK_TIERS = [500, 1000, 1500, 2000, 3000]  # уровни упаковки, ₸ — по отзыву флориста 26.12


def calc_price(lines, pack_price, svc=None) -> int:
    """Расчётная цена букета: цветы по ценам склада + упаковка + услуги. С ней сравнивают цену продажи.
    Себестоимость услуг не учитывается (решение владельца 26.12, PRD-3): прибыль и налоги этим не меняются."""
    return lines_total(lines) + int(pack_price or 0) + svc_total(svc)


def price_note(sale: int, calc: int) -> str:
    """«Цена 35 000 ₸ вместо расчётной 38 500 ₸ (скидка 9,1 %)» — для истории заказа; пусто, если цена расчётная."""
    x = price_vs_lines(sale, calc)
    if not x or not x["diff"]:
        return ""
    t = lambda n: f"{n:,}".replace(",", "\u00a0") + " ₸"
    pct = str(abs(x["pct"])).replace(".", ",").removesuffix(",0")
    return f"Цена {t(sale)} вместо расчётной {t(calc)} ({'наценка +' if x['diff'] > 0 else 'скидка −'}{pct} %)"


def clean_channels(raw) -> tuple[list[str] | None, str | None]:
    """Список каналов студии: непустые уникальные названия до 30 символов, от 1 до MAX_CHANNELS штук."""
    if not isinstance(raw, list):
        return None, "Неверный список каналов"
    out: list[str] = []
    for x in raw:
        v = re.sub(r"\s+", " ", str(x or "")).strip()
        if not v:
            continue
        if len(v) > 30:
            return None, f"«{v[:30]}…» — слишком длинное название (до 30 символов)"
        if v.lower() not in [o.lower() for o in out]:
            out.append(v)
    if not out:
        return None, "Оставьте хотя бы один канал"
    if len(out) > MAX_CHANNELS:
        return None, f"Не больше {MAX_CHANNELS} каналов"
    return out, None


def _norm(v) -> str:
    if isinstance(v, list):
        return lines_text(v)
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
    # подъезд, этаж и домофон не меняют адрес: «Абая 10, кв 5» и «Алматы, Абая, 10, подъезд 2, кв. 5» — одно место
    a = re.sub(r"\b(?:подъезд|этаж|домофон)\s*[^,\s]+|\bчастный дом\b|^\s*(?:г\.?\s*)?(?:алматы|астана)\b", " ", a)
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
    # «самовывоз», «заберу сам(а)», «заберём сами»: адрес не нужен
    if re.search(r"самовывоз|забер[уеё]м?\s+сам", text, re.I) and "addr" not in r:
        r["delivery"], tags["delivery"] = "pickup", "check"
    required = ["name", "phone", "due_date", "due_time", "items"] + ([] if r.get("delivery") == "pickup" else ["addr"])
    return {"fields": r, "tags": tags, "missing": [k for k in required if k not in r]}


# ---------------- важные даты заказчика ----------------
_MDAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def validate_client_date(data: dict, this_year: int) -> tuple[dict, dict]:
    """{title, date: 'ГГГГ-ММ-ДД' или 'ММ-ДД', remind_days?, recipient_id?} → (поля, ошибки). Год необязателен."""
    clean, errors = {}, {}
    title = " ".join(str(data.get("title") or "").split())
    if not title:
        errors["title"] = "Что за дата? Например, «День рождения мамы»"
    elif len(title) > 80:
        errors["title"] = "Слишком длинно (максимум 80 символов)"
    else:
        clean["title"] = title
    m = re.fullmatch(r"(?:(\d{4})-)?(\d{2})-(\d{2})", str(data.get("date") or "").strip())
    if not m:
        errors["date"] = "Укажите день и месяц"
    else:
        y, mo, d = (int(m.group(1)) if m.group(1) else None), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= d <= _MDAYS[mo - 1]) or (y is not None and not 1900 <= y <= this_year):
            errors["date"] = "Такой даты нет"
        elif y is not None and mo == 2 and d == 29 and not (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
            errors["date"] = "Такой даты нет"
        else:
            clean.update(month=mo, day=d, year=y)
    try:
        rd = int(data.get("remind_days", 3))
        if not 0 <= rd <= 30:
            raise ValueError
        clean["remind_days"] = rd
    except (TypeError, ValueError):
        errors["remind_days"] = "За сколько дней напомнить: от 0 до 30"
    return clean, errors


def next_occurrence(month: int, day: int, today: date) -> date:
    """Ближайший (сегодня или позже) день с этим числом и месяцем. 29 февраля в невисокосный год — 28 февраля."""
    for y in (today.year, today.year + 1):
        try:
            d = date(y, month, day)
        except ValueError:
            d = date(y, month, 28)
        if d >= today:
            return d
    return d


def upcoming_dates(rows: list[dict], today: date, days: int = 14) -> list[dict]:
    """Даты в ближайшие days дней, кроме уже отработанных в этом году. due — пора связаться (в пределах remind_days)."""
    out = []
    for r in rows:
        nd = next_occurrence(r["month"], r["day"], today)
        left = (nd - today).days
        if left > days or r.get("done_year") == nd.year:
            continue
        out.append({**r, "next": nd.isoformat(), "days_left": left, "due": left <= r["remind_days"],
                    "age": nd.year - r["year"] if r.get("year") else None})
    return sorted(out, key=lambda x: (x["days_left"], x["title"]))


# ---------- скидки и бонусы (docs/design/LOYALTY_PRICING.md) ----------
def int_field(v, lo, hi) -> int | None:
    """Целое lo..hi из формы (строка «1 000» тоже), иначе None."""
    try:
        n = int(str(v if v is not None else "").replace(" ", "").replace("\u00a0", "") or 0)
    except ValueError:
        return None
    return n if lo <= n <= hi else None


def pct_field(v, hi) -> Decimal | None:
    """Процент 0..hi с одним знаком после запятой («2,5» тоже)."""
    try:
        d = Decimal(str(v if v is not None else "").replace(",", ".").strip() or "0")
    except Exception:
        return None
    if not d.is_finite() or d < 0 or d > hi or d != d.quantize(Decimal("0.1")):
        return None
    return d


def bonus_cap(gross: int, max_pct: int) -> int:
    """Сколько бонусов можно списать с заказа: не больше max_pct % цены продажи (до бонусов), вниз до тенге."""
    return int((Decimal(gross) * Decimal(max_pct) / 100).to_integral_value(ROUND_FLOOR))


def bonus_accrual(price: int, paid: int, pct) -> int:
    """Бонусы за выполненный заказ: процент от полученных денег (не больше суммы заказа), вниз до тенге."""
    base = max(0, min(int(paid or 0), int(price or 0)))
    return int((Decimal(base) * Decimal(str(pct)) / 100).to_integral_value(ROUND_FLOOR))


def price_vs_lines(sale: int, lines_sum: int) -> dict | None:
    """Наценка (+) или скидка (−) цены продажи к сумме по составу, в % с одним знаком. None — сравнивать не с чем."""
    if not lines_sum or sale is None:
        return None
    pct = ((Decimal(sale) - Decimal(lines_sum)) * 100 / Decimal(lines_sum)).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return {"diff": int(sale) - int(lines_sum), "pct": float(pct)}


def florist_checks(o: dict) -> list[str]:
    """Проверка флориста перед «Собран» — только то, что есть в этом заказе.
    Открытку подписывает и вкладывает менеджер при передаче курьеру, поэтому её здесь нет."""
    checks = ["Состав и количество совпадают с заказом"]
    if (o.get("pack") or "").strip() or o.get("pack_price") or any(x.get("kind") == "material" for x in o.get("lines") or []):
        checks.append("Упаковка и материалы как в заказе")
    if o.get("svc"):
        checks.append("Услуги выполнены: " + lines_text(o["svc"]))
    checks.append("Цветы свежие, без повреждений")
    return checks
