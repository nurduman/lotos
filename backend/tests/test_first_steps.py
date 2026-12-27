"""PRD-6 «Первые шаги новой студии»: чек-лист, приглашение ссылкой, смена и сброс пароля, шаблон склада."""
import uuid

from tests.test_api import Client, new_studio
from tests.test_order_stock_roles import _login, _order, _staff


def _pg(sql):
    from conftest import pg
    r = pg(["-U", "crm_owner", "-d", "crm_test", "-At", "-c", sql])
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _tid(c):
    return _pg(f"SELECT tenant_id FROM users WHERE email = '{c.get('/api/me').json()['user']['email']}'")


def test_checklist_steps_and_hide(server):
    d = new_studio(server)
    me = d.get("/api/me").json()
    assert me["tenant"]["first_steps"] is True  # новая студия видит чек-лист
    st = d.get("/api/first-steps").json()
    assert st["done"] == 0 and st["total"] == 5 and [s["key"] for s in st["steps"]] == ["order", "team", "stock", "fixed", "payroll"]
    assert _order(server, d, items="Розы 5", price=10000).status_code == 201
    u, _ = _staff(server, d, "florist")
    d.post("/api/first-steps/stock-template", {"names": ["Пион"]}, expect=201)
    d.post("/api/fin/recurring", {"name": "Аренда", "category": "Аренда", "amount": 150000, "pay_day": 5}, expect=201)
    d.post("/api/fin/staff", {"name": u["name"], "user_id": u["id"], "salary": 100000}, expect=201)
    st = d.get("/api/first-steps").json()
    assert st["done"] == 5, st
    d.get("/api/first-steps")  # событие о шаге пишется один раз
    tid = _tid(d)
    assert _pg(f"SELECT count(*) FROM product_events WHERE tenant_id = '{tid}' AND name = 'onboarding_step_done'") == "5"
    h = d.post("/api/first-steps/hide", {"hidden": True}).json()
    assert h["hidden"] is True and d.get("/api/me").json()["tenant"]["first_steps"] is False
    assert _pg(f"SELECT props->>'steps_done' FROM product_events WHERE tenant_id = '{tid}' AND name = 'onboarding_hidden'") == "5"
    # менеджер и флорист чек-лист не видят
    _, mg = _staff(server, d, "manager")
    assert mg.get("/api/first-steps").status_code == 403
    # демо-студия чек-лист не показывает
    demo = Client(server, server_demo_token(server, "director"))
    assert demo.get("/api/me").json()["tenant"]["first_steps"] is False


def server_demo_token(server, role):
    return Client(server).post("/api/auth/demo", {"role": role}).json()["token"]


def test_invite_link_flow(server):
    d = new_studio(server)
    _, mg = _staff(server, d, "manager")
    _, fl = _staff(server, d, "florist")
    assert fl.post("/api/team/invites", {"role": "florist"}).status_code == 403
    assert mg.post("/api/team/invites", {"role": "director"}).status_code == 422  # директора зовёт только директор
    assert d.post("/api/team/invites", {"role": "boss"}).status_code == 422
    r = mg.post("/api/team/invites", {"role": "florist"}, expect=201).json()
    tok = r["token"]
    assert len(tok) >= 43 and r["path"] == f"/#join/{tok}"
    tid = _tid(d)
    # в базе только хэш
    assert _pg(f"SELECT count(*) FROM user_tokens WHERE token_hash = '{tok}' OR token_hash = encode(sha256('{tok}'::bytea), 'hex')") == "1"
    assert _pg(f"SELECT count(*) FROM user_tokens WHERE token_hash = '{tok}'") == "0"
    anon = Client(server)
    p = anon.get(f"/api/auth/link/{tok}").json()
    assert p["kind"] == "invite" and p["role"] == "florist" and p["studio"] == "Своя студия"
    assert [i["role"] for i in d.get("/api/team/invites").json()["invites"]] == ["florist"]
    email = f"inv-{uuid.uuid4().hex[:8]}@studio.kz"
    bad = anon.post("/api/auth/join", {"token": tok, "name": "", "email": "нет", "password": "1"})
    assert bad.status_code == 422 and set(bad.json()["error"]["fields"]) == {"name", "email", "password"}
    j = anon.post("/api/auth/join", {"token": tok, "name": "Дана", "email": email, "password": "password123"}, expect=201).json()
    assert j["user"]["role"] == "florist" and j["user"]["name"] == "Дана"
    me = Client(server, j["token"]).get("/api/me").json()
    assert me["user"]["email"] == email
    assert _pg(f"SELECT tenant_id FROM users WHERE email = '{email}'") == tid  # сотрудник своей студии
    # ссылка одноразовая
    assert anon.get(f"/api/auth/link/{tok}").status_code == 404
    assert anon.post("/api/auth/join", {"token": tok, "name": "Ещё", "email": "x" + email, "password": "password123"}).status_code == 404
    assert _login(server, email).get("/api/me").status_code == 200
    assert d.get("/api/team/invites").json()["invites"] == []
    # отзыв
    r2 = d.post("/api/team/invites", {"role": "manager"}, expect=201).json()
    other = new_studio(server, "Чужая")
    assert other.post(f"/api/team/invites/{r2['invite']['id']}/revoke").status_code == 404  # чужая студия
    d.post(f"/api/team/invites/{r2['invite']['id']}/revoke").raise_for_status()
    assert anon.get(f"/api/auth/link/{r2['token']}").status_code == 404
    # просроченная
    r3 = d.post("/api/team/invites", {"role": "manager"}, expect=201).json()
    _pg(f"UPDATE user_tokens SET expires_at = now() - interval '1 minute' WHERE id = '{r3['invite']['id']}'")
    assert anon.get(f"/api/auth/link/{r3['token']}").status_code == 404
    assert anon.get("/api/auth/link/короткий").status_code == 404
    assert _pg(f"SELECT string_agg(name, ',' ORDER BY name) FROM product_events WHERE tenant_id = '{tid}' AND name LIKE 'invite%'") == \
        "invite_accepted,invite_created,invite_created,invite_created"


def test_reset_link_and_change_password(server):
    d = new_studio(server)
    u, mg = _staff(server, d, "manager")
    _, mg2 = _staff(server, d, "manager")
    assert mg2.post(f"/api/team/{u['id']}/reset-link").status_code == 403  # только директор
    me_id = d.get("/api/me").json()["user"]["id"]
    assert d.post(f"/api/team/{me_id}/reset-link").status_code == 409
    other = new_studio(server, "Чужая")
    assert other.post(f"/api/team/{u['id']}/reset-link").status_code == 404
    r1 = d.post(f"/api/team/{u['id']}/reset-link", expect=201).json()
    r2 = d.post(f"/api/team/{u['id']}/reset-link", expect=201).json()
    anon = Client(server)
    assert anon.get(f"/api/auth/link/{r1['token']}").status_code == 404  # новая ссылка гасит прежнюю
    p = anon.get(f"/api/auth/link/{r2['token']}").json()
    assert p["kind"] == "reset" and p["email"] == u["email"]
    assert anon.post("/api/auth/reset", {"token": r2["token"], "password": "123"}).status_code == 422
    res = anon.post("/api/auth/reset", {"token": r2["token"], "password": "newpass456"})
    assert res.status_code == 200, res.text
    assert mg.get("/api/me").status_code == 401  # старый вход перестал работать
    assert Client(server, res.json()["token"]).get("/api/me").status_code == 200
    assert anon.post("/api/auth/login", {"email": u["email"], "password": "password123"}).status_code == 401
    assert anon.post("/api/auth/login", {"email": u["email"], "password": "newpass456"}).status_code == 200
    assert anon.post("/api/auth/reset", {"token": r2["token"], "password": "another789"}).status_code == 404  # одноразовая
    # смена своего пароля
    c = Client(server, res.json()["token"])
    e = c.post("/api/me/password", {"old": "wrong-pass", "new": "brandnew99"})
    assert e.status_code == 422 and "old" in e.json()["error"]["fields"]
    assert c.post("/api/me/password", {"old": "newpass456", "new": "short"}).status_code == 422
    ok = c.post("/api/me/password", {"old": "newpass456", "new": "brandnew99"})
    assert ok.status_code == 200
    assert c.get("/api/me").status_code == 401 and Client(server, ok.json()["token"]).get("/api/me").status_code == 200
    assert anon.post("/api/auth/login", {"email": u["email"], "password": "brandnew99"}).status_code == 200
    # отключённому сотруднику ссылку не дать
    d.post(f"/api/team/{u['id']}/active", {"active": False}).raise_for_status()
    assert d.post(f"/api/team/{u['id']}/reset-link").status_code == 409


def test_stock_template(server):
    d = new_studio(server)
    _, fl = _staff(server, d, "florist")
    assert fl.get("/api/first-steps/stock-template").status_code == 403
    t = d.get("/api/first-steps/stock-template").json()["items"]
    assert len(t) == 30 and {i["kind"] for i in t} == {"flower", "material"} and not any(i["exists"] for i in t)
    names = [i["name"] for i in t if i["kind"] == "flower"][:20]
    r = d.post("/api/first-steps/stock-template", {"names": names}, expect=201).json()
    assert len(r["added"]) == 20 and r["skipped"] == []
    items = {i["name"]: i for i in d.get("/api/stock").json()["items"]}
    assert len(items) == 20 and items["Гвоздика"]["aliases"] == "диантус, carnation" and items["Гвоздика"]["price"] == 0
    again = d.post("/api/first-steps/stock-template", {"names": ["Гвоздика", "Открытка"]}, expect=201).json()
    assert again == {"added": ["Открытка"], "skipped": ["Гвоздика"]}
    assert d.post("/api/first-steps/stock-template", {"names": ["Самолёт"]}).status_code == 422
    assert d.post("/api/first-steps/stock-template", {"names": []}).status_code == 422
    assert sum(i["exists"] for i in d.get("/api/first-steps/stock-template").json()["items"]) == 21
