"""Подсказки адреса из 2GIS (Catalog API 3.0, метод /suggests).

Что известно из документации 2GIS (docs.2gis.com/api/search/suggest):
  * адрес метода — https://catalog.api.2gis.com/3.0/suggests, ключ — параметр key (платная подписка,
    есть бесплатный демо-ключ на месяц);
  * suggest_type=address — подсказки улиц с номерами домов; sort_point=lon,lat — точка, от которой ищут;
  * fields=items.address,items.full_name — дополнительные поля ответа.
Разбор ответа написан осторожно (структура полей на настоящем ключе ещё не проверена): если в ответе нет
частей адреса, улица и дом берутся из названия. Ключ хранится только на сервере (DGIS_API_KEY) и в браузер
не попадает; в 2GIS уходят только набранные буквы адреса и город — без имён и телефонов клиентов.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from .domain.rules import CITIES

DGIS_URL = os.environ.get("DGIS_API_URL", "https://catalog.api.2gis.com/3.0")
TIMEOUT = 2.5  # секунд: подсказка, которая приходит дольше, уже не помогает — менеджер допишет адрес сам
CACHE_TTL = 600
_cache: dict[tuple, tuple[float, list]] = {}
KINDS = {"building", "street", "adm_div"}


class GeoError(Exception):
    """2GIS недоступен или отказал. Текст — для подсказки в форме."""


def key() -> str:
    return os.environ.get("DGIS_API_KEY", "").strip()


def _split(text: str) -> tuple[str, str]:
    """«Абая проспект, 10/1» → («Абая проспект», «10/1»)."""
    street, _, house = (text or "").rpartition(", ")
    if street and house and any(ch.isdigit() for ch in house) and len(house) <= 20:
        return street.strip(), house.strip()
    return (text or "").strip(), ""


def parse_item(it: dict, city: str) -> dict | None:
    if not isinstance(it, dict) or (it.get("type") and it.get("type") not in KINDS):
        return None
    full = str(it.get("full_name") or "")
    if full and city and city.lower() not in full.lower():
        return None  # другой город
    street = house = ""
    for comp in ((it.get("address") or {}).get("components") or []):
        if isinstance(comp, dict) and comp.get("street"):
            street, house = str(comp.get("street") or ""), str(comp.get("number") or "")
            break
    if not street:
        street, house = _split(str(it.get("address_name") or it.get("name") or ""))
        if it.get("type") == "street":
            street, house = str(it.get("name") or street), ""
    if not street:
        return None
    label = ", ".join(x for x in (street, house) if x)
    return {"street": street[:120], "house": house[:20], "city": city, "label": label[:200], "source": "2gis"}


def suggest(q: str, city: str, limit: int = 7) -> list[dict]:
    """Синхронный запрос (вызывать через asyncio.to_thread). Пустой ключ — пустой список."""
    k = key()
    if not k:
        return []
    ck = (q.lower(), city)
    hit = _cache.get(ck)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    lon, lat = CITIES.get(city, CITIES["Алматы"])
    params = {"q": q, "suggest_type": "address", "key": k, "sort_point": f"{lon},{lat}", "locale": "ru_KZ",
              "fields": "items.address,items.full_name", "page_size": str(limit)}
    url = f"{DGIS_URL}/suggests?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}), timeout=TIMEOUT) as r:
            data = json.loads(r.read(500_000))
    except urllib.error.HTTPError as e:
        raise GeoError("Ключ 2GIS не подходит или закончился" if e.code in (401, 403) else f"2GIS ответил ошибкой {e.code}")
    except (TimeoutError, OSError, ValueError):
        raise GeoError("2GIS не ответил вовремя")
    meta = (data.get("meta") or {}) if isinstance(data, dict) else {}
    if meta.get("code") in (401, 403):
        raise GeoError("Ключ 2GIS не подходит или закончился")
    items = ((data.get("result") or {}).get("items") or []) if isinstance(data, dict) else []
    out, seen = [], set()
    for it in items:
        p = parse_item(it, city)
        if p and p["label"].lower() not in seen:
            seen.add(p["label"].lower())
            out.append(p)
    if len(_cache) > 2000:
        _cache.clear()
    _cache[ck] = (time.monotonic() + CACHE_TTL, out)
    return out
