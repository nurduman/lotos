"""Загрузка заказов из Kaspi: заглушка API на 127.0.0.1:8799 отвечает в формате Kaspi Shop API v2."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import integrations as kaspi
from tests.test_api import mgr, new_studio, today  # noqa: F401  (фикстуры)

TOKEN = "kaspiTestToken0123456789abcdef"
STATE = {"mode": "ok", "orders": [], "seen_headers": []}


def _ms(dt):
    return int(dt.timestamp() * 1000)


def kaspi_order(code, *, phone="77011234567", planned=None, status="APPROVED_BY_BANK", mode="DELIVERY_LOCAL", addr="г. Алматы, ул. Абая 10"):
    planned = planned or datetime.now(timezone(timedelta(hours=5))) + timedelta(days=1)
    return {"id": f"id-{code}", "type": "orders", "attributes": {
        "code": code, "totalPrice": 24990.0, "creationDate": _ms(datetime.now(timezone.utc)), "plannedDeliveryDate": _ms(planned),
        "status": status, "state": "NEW", "deliveryMode": mode, "customer": {"firstName": "Алия", "lastName": "К.", "cellPhone": phone},
        "deliveryAddress": {"formattedAddress": addr}}}


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        STATE["seen_headers"].append(dict(self.headers))
        if STATE["mode"] == "401" or self.headers.get("X-Auth-Token") != TOKEN:
            self.send_response(401); self.end_headers(); return
        if STATE["mode"] == "slow":
            time.sleep(kaspi.TIMEOUT + 3)
        if "/entries" in self.path:
            code = self.path.split("/orders/id-")[1].split("/")[0]
            body = {"data": [{"attributes": {"quantity": 1, "basePrice": 24990, "offer": {"name": f"Букет 25 роз ({code})"}}}]}
        else:
            body = {"data": STATE["orders"]}
        raw = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/vnd.api+json"); self.end_headers(); self.wfile.write(raw)


@pytest.fixture(scope="module", autouse=True)
def stub():
    srv = ThreadingHTTPServer(("127.0.0.1", 8799), Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield
    srv.shutdown()


def test_token_is_sealed_and_never_returned():
    blob = kaspi.seal("secret-secret-secret-secret", TOKEN)
    assert TOKEN not in blob and kaspi.unseal("secret-secret-secret-secret", blob) == TOKEN
    with pytest.raises(Exception):
        kaspi.unseal("другой-секрет-другой-секрет", blob)
    assert kaspi.clean_token("short") is None and kaspi.clean_token("abc def ghi jkl mno pqr") is None


def test_map_kaspi_order():
    t = datetime.now(timezone(timedelta(hours=5))).date()
    o = kaspi_order("555", planned=datetime(t.year, t.month, t.day, 18, 30, tzinfo=timezone(timedelta(hours=5))) + timedelta(days=2))
    o["_entries"] = [{"attributes": {"quantity": 2, "offer": {"name": "Розы 15 шт"}}}]
    f = kaspi.map_kaspi(o, 5, t)
    assert f["ext_id"] == "555" and f["phone"] == "+77011234567" and f["name"] == "Алия К."
    assert f["due_date"] == (t + timedelta(days=2)).isoformat() and f["due_time"] == "18:30"
    assert f["items"] == "Розы 15 шт × 2" and f["price"] == f["paid"] == 24990 and f["pay_method"] == "Kaspi"
    assert kaspi.map_kaspi(kaspi_order("556", status="CANCELLED"), 5, t) is None
    p = kaspi.map_kaspi(kaspi_order("557", mode="PICKUP"), 5, t)
    assert p["delivery"] == "pickup" and p["addr"] == ""
    # дата в прошлом (заказ на сегодня, создан вчера) — не раньше сегодняшнего дня
    assert kaspi.map_kaspi(kaspi_order("558", planned=datetime.now(timezone.utc) - timedelta(days=2)), 5, t)["due_date"] == t.isoformat()


def test_kaspi_sync_flow(server, mgr):
    d = new_studio(server)
    assert d.get("/api/integrations/kaspi").json() == {"connected": False}
    assert d.post("/api/integrations/kaspi/sync", {}).json()["created"] == []
    assert d.call("PUT", "/api/integrations/kaspi", {"token": "плохой токен"}).status_code == 422
    v = d.call("PUT", "/api/integrations/kaspi", {"token": TOKEN}, expect=200).json()
    assert v["connected"] and v["token_tail"] == TOKEN[-4:] and "token" not in v and "token_enc" not in v
    STATE.update(mode="ok", orders=[kaspi_order("1001"), kaspi_order("1002", status="CANCELLED"), kaspi_order("1003", phone="")])
    r = d.post("/api/integrations/kaspi/sync", {}, expect=200).json()
    assert [x["name"] for x in r["created"]] == ["Алия К."] and r["skipped"] == 1 and "№1003" in r["error"]
    assert STATE["seen_headers"][-1]["X-Auth-Token"] == TOKEN
    o = d.get(f"/api/orders/{r['created'][0]['id']}").json()
    assert o["order"]["channel"] == "Kaspi" and o["order"]["pay"] == "Оплачено" and "Букет 25 роз (1001)" in o["order"]["items"]
    assert o["events"][0]["text"] == "Заказ из Kaspi (№1001)"
    # повторная проверка раньше минуты ничего не делает; позже — не создаёт дубль
    assert d.post("/api/integrations/kaspi/sync", {}).json().get("recent") is True
    import conftest
    assert conftest.pg(["-U", "crm_owner", "-d", "crm_test", "-c", "UPDATE integrations SET last_sync = now() - interval '2 minutes'"]).returncode == 0
    assert d.post("/api/integrations/kaspi/sync", {}).json()["created"] == []
    assert d.get("/api/integrations/kaspi").json()["imported"] == 1


def test_kaspi_errors_and_access(server, mgr):
    import conftest
    d = new_studio(server)
    d.call("PUT", "/api/integrations/kaspi", {"token": TOKEN}, expect=200)
    STATE.update(mode="401", orders=[])
    r = d.post("/api/integrations/kaspi/sync", {}, expect=200).json()
    assert "не принял токен" in r["error"] and d.get("/api/integrations/kaspi").json()["last_error"] == r["error"]
    # медленный Kaspi: ответ студии ограничен по времени, а не висит
    assert conftest.pg(["-U", "crm_owner", "-d", "crm_test", "-c", "UPDATE integrations SET last_sync = NULL"]).returncode == 0
    STATE.update(mode="slow")
    t0 = time.time()
    r = d.call("POST", "/api/integrations/kaspi/sync", {})
    assert r.status_code == 200 and "не отвечает" in r.json()["error"] and time.time() - t0 < kaspi.TIMEOUT + 2
    STATE.update(mode="ok")
    # токен ставит только директор; в демо — нельзя; другая студия не видит чужое подключение
    assert mgr.call("PUT", "/api/integrations/kaspi", {"token": TOKEN}).status_code == 403
    assert new_studio(server).get("/api/integrations/kaspi").json() == {"connected": False}
    assert d.call("PUT", "/api/integrations/kaspi", {"enabled": False}, expect=200).json()["enabled"] is False
    assert d.post("/api/integrations/kaspi/sync", {}).json()["created"] == []
    assert d.call("DELETE", "/api/integrations/kaspi", expect=200).json() == {"connected": False}
