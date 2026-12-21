"""Структурированный адрес доставки и подсказки адреса: заглушка 2GIS на 127.0.0.1:8798 (формат Catalog API 3.0)."""
import json
import threading
import time
import uuid
import urllib.parse
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import geo
from app.domain import rules
from tests.test_api import flor, mgr, new_studio, today  # noqa: F401  (фикстуры)

STATE = {"mode": "ok", "seen": []}


def dgis_item(street, number, city="Алматы"):
    return {"type": "building", "name": f"{street}, {number}", "full_name": f"{city}, {street}, {number}",
            "address": {"components": [{"type": "street_number", "street": street, "number": number}]}}


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        STATE["seen"].append(qs)
        if STATE["mode"] == "403" or qs.get("key") != ["test-2gis-key"]:
            self.send_response(403); self.end_headers(); return
        if STATE["mode"] == "slow":
            time.sleep(geo.TIMEOUT + 2)
        q = qs["q"][0]
        items = [dgis_item("Абая проспект", "10"), dgis_item("Абая проспект", "10/1"),
                 dgis_item("Абая проспект", "52", city="Астана"), {"type": "street", "name": "Абая проспект", "full_name": "Алматы, Абая проспект"},
                 {"type": "branch", "name": "Кафе на Абая"}] if "аба" in q.lower() else []
        raw = json.dumps({"meta": {"code": 200}, "result": {"items": items, "total": len(items)}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(raw)


@pytest.fixture(scope="module", autouse=True)
def stub():
    srv = ThreadingHTTPServer(("127.0.0.1", 8798), Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield
    srv.shutdown()


PARTS = {"city": "Алматы", "street": "Абая проспект", "house": "10", "entrance": "2", "floor": "5", "apt": "12", "intercom": "12К", "kind": "flat"}


def _body(server, **extra):
    u = uuid.uuid4().hex[:6]
    return {"name": f"Клиент {u}", "phone": f"+7705{int(u, 16) % 10_000_000:07d}", "items": "Букет",
            "due_date": (today(server) + timedelta(days=1)).isoformat(), "due_time": "12:00", "channel": "WhatsApp", **extra}


def test_compose_and_validate_parts():
    assert rules.compose_addr(PARTS) == "Алматы, Абая проспект, 10, подъезд 2, этаж 5, кв. 12, домофон 12К"
    assert rules.compose_addr({"city": "Астана", "street": "Мангилик Ел", "house": "55", "apt": "301", "kind": "office"}) == "Астана, Мангилик Ел, 55, офис 301"
    assert rules.compose_addr({"street": "Луговая", "house": "7", "kind": "house"}) == "Луговая, 7, частный дом"
    _, err = rules.parse_addr_parts({"street": "Абая", "apt": "5"})
    assert err == {"addr_house": "Укажите номер дома"}
    assert rules.parse_addr_parts({"street": "x", "house": "1", "hack": "1"})[1] == {"addr": "Неверный адрес"}
    assert rules.parse_addr_parts({"street": "x", "house": "1", "kind": "дворец"})[1] == {"addr_kind": "Выберите тип здания"}
    assert "addr_apt" in rules.parse_addr_parts({"street": "x", "house": "1", "apt": "9" * 21})[1]
    # дубли: тот же дом и квартира в старой строке и в новом адресе — одно место
    assert rules.norm_addr("ул. Абая 10, кв 12") == rules.norm_addr(rules.compose_addr({**PARTS, "street": "Абая"}))


def test_order_with_parts_saved_composed_and_hidden_from_florist(server, mgr, flor):
    r = mgr.post("/api/orders", _body(server, addr="будет заменён", addr_parts=PARTS))
    assert r.status_code == 201, r.text
    o = r.json()["order"]
    assert o["addr"] == rules.compose_addr(PARTS) and o["addr_parts"] == PARTS
    # правка этажа: строка адреса пересобирается, флорист не видит ни строку, ни части
    p = mgr.call("PATCH", f"/api/orders/{o['id']}", {"addr_parts": {**PARTS, "floor": "7"}, "base_rev": o["rev"]}, expect=200).json()["order"]
    assert "этаж 7" in p["addr"] and p["addr_parts"]["floor"] == "7"
    mgr.post(f"/api/orders/{o['id']}/send", {}, expect=200)
    fo = flor.get(f"/api/orders/{o['id']}", expect=200).json()["order"]
    assert "addr" not in fo and "addr_parts" not in fo
    # ошибки по частям — с ключами полей формы; без дома нельзя
    bad = mgr.post("/api/orders", _body(server, addr_parts={"city": "Алматы", "street": "Абая"}))
    assert bad.status_code == 422 and bad.json()["error"]["fields"] == {"addr_house": "Укажите номер дома"}
    # самовывоз очищает адрес; адрес одной строкой (старые клиенты API) по-прежнему работает
    s = mgr.call("PATCH", f"/api/orders/{o['id']}", {"delivery": "pickup", "addr": "", "addr_parts": {}, "base_rev": p["rev"]}, expect=200).json()["order"]
    assert s["addr"] == "" and s["addr_parts"] == {}
    old = mgr.post("/api/orders", _body(server, addr=f"ул. Жибек Жолы {uuid.uuid4().hex[:4]}"), expect=201).json()["order"]
    assert old["addr_parts"] == {} and old["addr"].startswith("ул. Жибек Жолы")


def test_suggest_history_2gis_and_fallbacks(server):
    d = new_studio(server)
    assert d.get("/api/address/suggest?q=Аб").json() == {"items": [], "provider": "none"}
    d.post("/api/orders", _body(server, addr_parts={**PARTS, "street": "Абая проспект", "house": "150", "apt": "3"}), expect=201)
    STATE.update(mode="ok", seen=[])
    r = d.get("/api/address/suggest?q=" + urllib.parse.quote("абая")).json()
    assert r["provider"] == "2gis"
    hist, found = [x for x in r["items"] if x["source"] == "history"], [x for x in r["items"] if x["source"] == "2gis"]
    # своя история — первой и с квартирой; из 2GIS — только Алматы, только здания и улицы, без повторов
    assert len(hist) == 1 and hist[0]["apt"] == "3" and hist[0]["house"] == "150"
    assert [(x["street"], x["house"]) for x in found] == [("Абая проспект", "10"), ("Абая проспект", "10/1"), ("Абая проспект", "")]
    seen = STATE["seen"][-1]
    # в 2GIS уходят только буквы адреса, ключ и точка города — без данных клиента
    assert seen["q"] == ["абая"] and seen["suggest_type"] == ["address"] and seen["sort_point"] == ["76.9286,43.2567"]
    assert set(seen) <= {"q", "suggest_type", "key", "sort_point", "locale", "fields", "page_size"}
    # повтор того же запроса — из кэша, без обращения к 2GIS
    n = len(STATE["seen"]); d.get("/api/address/suggest?q=" + urllib.parse.quote("абая")); assert len(STATE["seen"]) == n
    # Астана: другая точка поиска
    d.get("/api/address/suggest?city=" + urllib.parse.quote("Астана") + "&q=" + urllib.parse.quote("абая"))
    assert STATE["seen"][-1]["sort_point"] == ["71.4704,51.1605"]
    # ключ отклонён и медленный 2GIS: история остаётся, ответ быстрый, форма не ломается
    STATE.update(mode="403")
    r = d.get("/api/address/suggest?q=" + urllib.parse.quote("абая 1")).json()
    assert r["provider"] == "error" and "Ключ 2GIS" in r["warning"] and len(r["items"]) == 1
    STATE.update(mode="slow")
    t0 = time.time()
    r = d.get("/api/address/suggest?q=" + urllib.parse.quote("абая 15")).json()
    assert r["provider"] == "error" and "не ответил" in r["warning"] and time.time() - t0 < geo.TIMEOUT + 1.5
    STATE.update(mode="ok")


def test_suggest_isolation_access_and_city(server, mgr, flor):
    d, other = new_studio(server), new_studio(server)
    d.post("/api/orders", _body(server, addr_parts={**PARTS, "street": "Тайная улица", "house": "1"}), expect=201)
    q = "?q=" + urllib.parse.quote("тайная")
    assert len([x for x in d.get("/api/address/suggest" + q).json()["items"] if x["source"] == "history"]) == 1
    assert [x for x in other.get("/api/address/suggest" + q).json()["items"] if x["source"] == "history"] == []
    assert flor.call("GET", "/api/address/suggest" + q).status_code == 403
    # город студии: ставит директор, не в демо; менеджеру — 403
    assert d.call("PUT", "/api/settings/city", {"city": "Астана"}, expect=200).json() == {"city": "Астана"}
    assert d.get("/api/me").json()["tenant"]["city"] == "Астана"
    assert d.call("PUT", "/api/settings/city", {"city": ""}).status_code == 422
    assert mgr.call("PUT", "/api/settings/city", {"city": "Астана"}).status_code == 403
    assert geo.parse_item({"type": "building", "name": "Абая, 1", "full_name": "Астана, Абая, 1"}, "Алматы") is None
    assert geo.parse_item({"name": "Сатпаева, 90/1"}, "Алматы")["house"] == "90/1"
