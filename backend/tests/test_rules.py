from datetime import date
from app.domain.rules import *

TODAY = date(2026, 12, 16)


def test_phone():
    assert normalize_phone("8 (700) 123-45-67") == "+77001234567"
    assert normalize_phone("+7 700 123 45 67") == "+77001234567"
    assert normalize_phone("7001234567") == "+77001234567"
    assert normalize_phone("123") is None
    assert normalize_phone("") is None


def test_parse_main_message():
    m = parse_message("Добрый день! Нужны 15 розовых пионов на завтра к 18:00. Привезти на ул. Абая 10, кв. 5. Упаковка белая. Открытку напишите: «Люблю тебя»", TODAY)
    f = m["fields"]
    assert f["items"] == "Пионы розовые, 15 шт."
    assert f["addr"] == "ул. Абая 10, кв. 5"
    assert f["due_time"] == "18:00" and f["due_date"] == "2026-12-17"
    assert f["pack"] == "Белая" and f["card"] == "Люблю тебя"
    assert set(m["missing"]) == {"name", "phone"}
    assert m["tags"]["due_date"] == "check"


def test_parse_variants():
    m = parse_message("Хочу 9 красных роз и 5 белых хризантем, 8 700 111 22 33, сегодня к 16 часам, пр. Назарбаева 5", TODAY)
    f = m["fields"]
    assert f["items"] == "Розы красные, 9 шт.; Хризантемы белые, 5 шт."
    assert f["phone"] == "+77001112233"
    assert f["due_time"] == "16:00" and f["due_date"] == "2026-12-16"
    assert f["addr"] == "пр. Назарбаева 5"
    m = parse_message("Нужен букет 20.12 в 14:30, это Асель", TODAY)
    assert m["fields"]["due_date"] == "2026-12-20" and m["fields"]["name"] == "Асель"
    m = parse_message("доставка 5 января", TODAY)
    assert m["fields"]["due_date"] == "2027-01-05"
    assert parse_message("", TODAY)["fields"] == {}
    # «кв. 5» не принимается за время
    assert "due_time" not in parse_message("ул. Абая 10, кв. 5", TODAY)["fields"]


def test_validate():
    ok = dict(name="Аська", phone="8 700 123 45 67", addr="ул. Абая 1", due_date="2026-12-17", due_time="9:05", items="Розы")
    clean, err = validate_order(ok, TODAY)
    assert not err and clean["phone"] == "+77001234567" and clean["due_time"] == "09:05"
    _, err = validate_order({}, TODAY)
    assert set(err) == {"name", "phone", "addr", "due_date", "due_time", "items"}
    _, err = validate_order({**ok, "due_date": "2026-12-15"}, TODAY)
    assert "due_date" in err
    _, err = validate_order({**ok, "due_time": "25:00", "price": "abc", "channel": "X"}, TODAY)
    assert {"due_time", "price", "channel"} <= set(err)
    clean, err = validate_order({"pack": "Крафт"}, TODAY, require_all=False)
    assert clean == {"pack": "Крафт"} and not err


def test_diff():
    old = {"due_time": "15:00", "pack": "Крафт", "name": "А"}
    d = diff_order(old, {"due_time": "16:00", "pack": "Крафт", "name": "А"})
    assert d == [{"field": "due_time", "label": "Время", "was": "15:00", "now": "16:00"}]
    assert diff_order(old, {"pack": "Крафт"}) == []


def test_duplicates():
    existing = [
        {"id": 1, "status": "new", "addr": "ул. Абая 10, кв. 5", "phone": "+77001", "due_time": "18:00"},
        {"id": 2, "status": "done", "addr": "ул. Абая 10, кв. 5", "phone": "+77001", "due_time": "18:00"},
        {"id": 3, "status": "new", "addr": "ул. Другая 1", "phone": "+77002", "due_time": "18:00"},
        {"id": 4, "status": "new", "addr": "ул. Абая 10, кв. 5", "phone": "+77009", "due_time": "23:00"},
    ]
    got = find_duplicates({"addr": "Улица Абая 10 кв 5", "phone": "+77003", "due_time": "18:30"}, existing)
    assert [o["id"] for o in got] == [1]
    got = find_duplicates({"addr": "x", "phone": "+77002", "due_time": "19:00"}, existing)
    assert [o["id"] for o in got] == [3]
