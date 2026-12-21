"""RM-02: повтор финансовой операции (двойной клик, повтор после обрыва) не записывает её дважды."""
import concurrent.futures as cf
import uuid

from tests.test_finance import dirc  # noqa: F401


def test_entry_repeat_is_recorded_once(server, dirc):
    key = uuid.uuid4().hex
    body = {"kind": "expense", "category": "Аренда", "amount": 12345, "account": "Kaspi", "idem": key}
    a = dirc.post("/api/fin/entries", body, expect=201).json()["entry"]
    b = dirc.post("/api/fin/entries", body, expect=200).json()["entry"]
    assert a["id"] == b["id"]


def test_tax_pay_double_click_is_recorded_once(server, dirc):
    key = uuid.uuid4().hex
    body = {"period": "quarter", "ref": "2026-10-01", "amount": 2222, "idem": key}
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda _: dirc.post("/api/fin/taxes/pay", body), range(4)))
    assert sorted(r.status_code for r in res) == [200, 200, 200, 201]
    assert len({r.json()["entry"]["id"] for r in res}) == 1


def test_without_key_behaviour_unchanged(server, dirc):
    body = {"kind": "income", "category": "Прочий доход", "amount": 100, "account": "Наличные"}
    a = dirc.post("/api/fin/entries", body, expect=201).json()["entry"]
    b = dirc.post("/api/fin/entries", body, expect=201).json()["entry"]
    assert a["id"] != b["id"]
