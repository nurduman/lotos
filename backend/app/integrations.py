"""Загрузка заказов из площадок. Сейчас — Kaspi Магазин (API v2 по токену магазина).

Что известно из официального руководства Kaspi (guide.kaspi.kz/partner/ru/shop/api):
  * адрес списка заказов — https://kaspi.kz/shop/api/v2/orders, токен — в заголовке X-Auth-Token,
    Content-Type: application/vnd.api+json; токен магазин формирует в «Настройки → Токен API»;
  * фильтры: дата создания в миллисекундах, состояние, тип доставки; постраничный вывод;
  * статусы заказа: APPROVED_BY_BANK, ACCEPTED_BY_MERCHANT, COMPLETED, CANCELLED, CANCELLING, RETURNED.
Названия полей заказа (customer, deliveryAddress, plannedDeliveryDate, entries) взяты по описанию API,
но на настоящем магазине ещё не проверены: разбор написан осторожно, и всё, чего нет в ответе,
менеджер дописывает в заказе сам. Проверить на реальном токене до включения у клиентов.
"""
import base64
import time
import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KASPI_URL = os.environ.get("KASPI_API_URL", "https://kaspi.kz/shop/api/v2")
TIMEOUT = 5  # секунд на один запрос к площадке
BUDGET = 8  # секунд на всю проверку: дольше пользователь ждать не должен, остальное заберём в следующий раз
LOOKBACK_DAYS = 3  # за сколько дней забираем новые заказы при каждой проверке
OPEN_STATUSES = {"APPROVED_BY_BANK", "ACCEPTED_BY_MERCHANT"}


class SourceError(Exception):
    """Площадка недоступна или отказала. Текст — для показа директору (без токена)."""


# ---------------- шифрование токена ----------------
def _key(secret: str) -> bytes:
    # отдельный ключ от того же секрета приложения: подписи сессий и токены площадок не пересекаются
    return hashlib.sha256(("lotos-integrations:" + secret).encode()).digest()


def seal(secret: str, token: str) -> str:
    nonce = os.urandom(12)
    return base64.b64encode(nonce + AESGCM(_key(secret)).encrypt(nonce, token.encode(), b"kaspi")).decode()


def unseal(secret: str, blob: str) -> str:
    raw = base64.b64decode(blob)
    return AESGCM(_key(secret)).decrypt(raw[:12], raw[12:], b"kaspi").decode()


def clean_token(raw) -> str | None:
    t = str(raw or "").strip()
    return t if re.fullmatch(r"[A-Za-z0-9+/=_\-.]{16,200}", t) else None


# ---------------- запросы к Kaspi ----------------
def _get(token: str, path: str, params: dict | None = None, timeout: float = TIMEOUT) -> dict:
    url = f"{KASPI_URL}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-Auth-Token": token, "Content-Type": "application/vnd.api+json",
                                               "Accept": "application/vnd.api+json", "User-Agent": "LotosCRM/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=max(0.5, timeout)) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise SourceError("Kaspi не принял токен. Сформируйте новый в кабинете Kaspi: Настройки → Токен API") from None
        raise SourceError(f"Kaspi ответил ошибкой {e.code}. Попробуем при следующей проверке") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SourceError("Kaspi сейчас не отвечает. Попробуем при следующей проверке") from None
    except ValueError:
        raise SourceError("Kaspi прислал непонятный ответ") from None


def fetch_kaspi(token: str, now: datetime) -> list[dict]:
    """Новые заказы магазина за последние дни, с позициями. Синхронно — вызывать через asyncio.to_thread."""
    since = int((now - timedelta(days=LOOKBACK_DAYS)).timestamp() * 1000)
    end = time.monotonic() + BUDGET
    left = lambda: min(TIMEOUT, end - time.monotonic())  # noqa: E731
    out, page = [], 0
    while page < 5 and left() > 0.5:  # не больше 500 заказов за проверку
        data = _get(token, "/orders", {"page[number]": page, "page[size]": 100,
                                       "filter[orders][creationDate][$ge]": since, "filter[orders][state]": "NEW"}, left())
        rows = data.get("data") or []
        for o in rows:
            o["_entries"] = []  # без позиций заказ всё равно создаём: менеджер увидит его и допишет состав
            if left() > 0.5:
                try:
                    o["_entries"] = (_get(token, f"/orders/{urllib.parse.quote(str(o.get('id', '')))}/entries", None, left()).get("data") or [])
                except SourceError:
                    pass
        out += rows
        if len(rows) < 100:
            break
        page += 1
    return out


# ---------------- заказ Kaspi → поля заказа студии ----------------
def _ms_to_local(ms, tz_hours: int):
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone(timedelta(hours=tz_hours)))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def map_kaspi(o: dict, tz_hours: int, today) -> dict | None:
    """Поля для POST-валидации заказа. None — заказ не для студии (отменён, без номера)."""
    a = o.get("attributes") or {}
    code = str(a.get("code") or o.get("id") or "").strip()[:40]
    if not code or (a.get("status") and a["status"] not in OPEN_STATUSES):
        return None
    cust = a.get("customer") or {}
    name = (str(cust.get("name") or "").strip() or f"{cust.get('firstName') or ''} {cust.get('lastName') or ''}".strip() or "Покупатель Kaspi")[:120]
    phone = re.sub(r"\D", "", str(cust.get("cellPhone") or ""))
    phone = "+7" + phone[-10:] if len(phone) >= 10 else ""
    when = _ms_to_local(a.get("plannedDeliveryDate") or a.get("deliveryDate"), tz_hours) or _ms_to_local(a.get("creationDate"), tz_hours)
    due = when.date() if when else today
    if due < today:
        due = today
    addr = str((a.get("deliveryAddress") or {}).get("formattedAddress") or "").strip()[:200]
    pickup = "PICKUP" in str(a.get("deliveryMode") or "").upper() or not addr
    items = []
    for e in o.get("_entries") or []:
        ea = e.get("attributes") or {}
        nm = str((ea.get("offer") or {}).get("name") or (ea.get("product") or {}).get("name") or ea.get("name") or "").strip()
        q = ea.get("quantity")
        if nm:
            items.append(f"{nm} × {q}" if q else nm)
    try:
        price = max(0, int(round(float(a.get("totalPrice") or 0))))
    except (TypeError, ValueError):
        price = 0
    return {
        "ext_id": code,
        "name": name, "phone": phone,
        "delivery": "pickup" if pickup else "delivery", "addr": "" if pickup else addr,
        "due_date": due.isoformat(), "due_time": when.strftime("%H:%M") if when and when.date() >= today else "12:00",
        "items": ("; ".join(items) or f"Заказ Kaspi №{code} — уточните состав в кабинете Kaspi")[:300],
        "comment": f"Kaspi №{code}"[:300],
        # заказ в Kaspi одобрен банком — оплачен через Kaspi
        "price": price, "paid": price, "pay_method": "Kaspi", "channel": "Kaspi",
    }
