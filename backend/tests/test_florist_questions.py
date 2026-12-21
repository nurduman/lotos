"""Флорист спрашивает менеджера из заказа; менеджер отвечает; вопрос виден на доске."""
from tests.test_api import Client, flor, mgr, new_studio  # noqa: F401  (фикстуры)
from tests.test_order_conflicts import new_order


def test_question_and_answer_flow(server, mgr, flor):
    o = new_order(server, mgr, days=0, send=True)
    assert o["question"] == "none"
    # пустой и слишком длинный вопрос
    assert flor.post(f"/api/orders/{o['id']}/question", {"text": "  "}).status_code == 422
    assert flor.post(f"/api/orders/{o['id']}/question", {"text": "x" * 301}).status_code == 422
    flor.post(f"/api/orders/{o['id']}/question", {"text": "Нет красных роз — можно бордовые?"}, expect=200)
    row = next(x for x in mgr.get("/api/orders?date=today").json()["orders"] if x["id"] == o["id"])
    assert row["question"] == "open"
    # менеджер не может «задать вопрос», флорист — ответить
    assert mgr.post(f"/api/orders/{o['id']}/question", {"text": "?"}).status_code == 403
    assert flor.post(f"/api/orders/{o['id']}/answer", {"text": "да"}).status_code == 403
    r = mgr.post(f"/api/orders/{o['id']}/answer", {"text": "Да, бордовые подойдут"}, expect=200).json()["order"]
    assert r["question"] == "answered"
    assert mgr.post(f"/api/orders/{o['id']}/answer", {"text": "ещё"}).status_code == 409
    # флорист видит переписку в заказе; правкой заказа это не считается
    d = flor.get(f"/api/orders/{o['id']}").json()
    kinds = [e["kind"] for e in d["events"]]
    assert "question" in kinds and "answer" in kinds
    assert d["events"][-1]["text"] == "Да, бордовые подойдут"
    assert not d["order"]["changed"] and not mgr.get(f"/api/orders/{o['id']}").json()["order"]["unsent"]


def test_question_only_for_orders_in_assembly(server, mgr, flor):
    o = new_order(server, mgr, days=0)  # не отправлен флористу
    assert flor.post(f"/api/orders/{o['id']}/question", {"text": "?"}).status_code == 404


def test_question_isolated_between_studios(server, mgr):
    o = new_order(server, mgr, days=0, send=True)
    other = new_studio(server)
    assert other.post(f"/api/orders/{o['id']}/answer", {"text": "чужой"}).status_code == 404
