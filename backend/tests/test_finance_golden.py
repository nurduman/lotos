"""Регрессия финансовых формул: эталонные значения, зафиксированные по текущему коду (декабрь 2026).

Тест не проверяет правильность формул по законодательству РК — только то, что они НЕ меняются незаметно.
Менять формулы и эти числа можно только по задокументированному требованию и с подписью бухгалтера (CLAUDE.md).

Важно: Python round() округляет половину к чётному (5002.5 -> 5002, 16012.5 -> 16012, 2.5 -> 2).
Случаи с половиной тенге зафиксированы отдельно (HALF_CASES), чтобы переход на Decimal / ROUND_HALF_UP
был осознанным решением, а не побочным эффектом.
"""
import pytest

from app.domain import finance as fin

ST = fin.merge_settings(None)
KEYS = ("gross", "opv", "vosms", "ipn", "net", "opvr", "so", "oosms", "employer", "withheld", "cost")

# (оклад, бонус, доплата, штраф) -> gross, opv, vosms, ipn, net, opvr, so, oosms, employer, withheld, cost
PAYROLL = {
    (0, 0, 0, 0): (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    (85000, 0, 0, 0): (85000, 8500, 1700, 0, 74800, 2975, 3825, 2550, 9350, 10200, 94350),               # МЗП
    (129750, 0, 0, 0): (129750, 12975, 2595, 0, 114180, 4541, 5839, 3892, 14272, 15570, 144022),          # 30 МРП
    (150000, 12345, 5000, 2000): (165345, 16534, 3307, 1575, 143929, 5787, 7441, 4960, 18188, 21416, 183533),
    (300000, 0, 0, 0): (300000, 30000, 6000, 13425, 250575, 10500, 13500, 9000, 33000, 49425, 333000),
    (600000, 0, 0, 0): (600000, 60000, 12000, 39825, 488175, 21000, 27000, 18000, 66000, 111825, 666000),   # СО: потолок 7 МЗП
    (2_000_000, 0, 0, 0): (2000000, 200000, 34000, 163625, 1602375, 70000, 29750, 60000, 159750, 397625, 2159750),  # ВОСМС: 20 МЗП
    (4_250_001, 0, 0, 0): (4250001, 425000, 34000, 366125, 3424876, 148750, 29750, 102000, 280500, 825125, 4530501),  # ОПВ: 50 МЗП
    (5_000_000, 0, 0, 0): (5000000, 425000, 34000, 441125, 4099875, 148750, 29750, 102000, 280500, 900125, 5280500),  # ООСМС: 40 МЗП
    (100000, 0, 0, 200000): (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),                                          # штраф больше начисления
}
HALF_CASES = {
    (160125, 0, 0, 0): (160125, 16012, 3202, 1116, 139795, 5604, 7206, 4804, 17614, 20330, 177739),  # ОПВ 16012.5
    (50025, 0, 0, 0): (50025, 5002, 1000, 0, 44023, 1751, 2251, 1501, 5503, 6002, 55528),            # ОПВ 5002.5, ВОСМС 1000.5
}


@pytest.mark.parametrize("args,expected", list(PAYROLL.items()) + list(HALF_CASES.items()))
def test_payroll_golden(args, expected):
    r = fin.calc_payroll(*args, ST)
    assert tuple(r[k] for k in KEYS) == expected


def test_payroll_identities():
    for args in list(PAYROLL) + list(HALF_CASES):
        r = fin.calc_payroll(*args, ST)
        assert r["net"] == r["gross"] - r["withheld"]
        assert r["withheld"] == r["opv"] + r["vosms"] + r["ipn"]
        assert r["employer"] == r["opvr"] + r["so"] + r["oosms"]
        assert r["cost"] == r["gross"] + r["employer"]


def test_payroll_custom_settings_golden():
    st = dict(ST, mzp=70000, mrp=3692, deduction_mrp=14, so=3.5, opvr=1.5)
    r = fin.calc_payroll(400000, 0, 0, 0, st)
    assert tuple(r[k] for k in KEYS) == (400000, 40000, 8000, 30031, 321969, 6000, 12600, 12000, 30600, 78031, 430600)


def test_default_settings_unchanged():
    assert fin.DEFAULT_SETTINGS == {
        "regime": "simplified", "income_tax_rate": 4.0, "mrp": 4325, "mzp": 85000, "opv": 10.0, "vosms": 2.0,
        "ipn": 10.0, "deduction_mrp": 30, "so": 5.0, "oosms": 3.0, "opvr": 3.5,
    }


def test_bonus_golden():
    got = [fin.bonus_amount(p, b) for p, b in [(5, 123450), (2.5, 100), (0, 1000), (None, 1000), (3.33, 99999), (1.5, 333)]]
    assert got == [6172, 2, 0, 0, 3330, 5]


def test_parse_amount_golden():
    got = [fin.parse_amount(v) for v in ["12 000", "12 000 ₸", "1000,5", "2.5", "0", "-5", "1e9", "1000000001", "abc"]]
    assert got == [12000, 12000, 1000, 2, None, None, 1_000_000_000, None, None]


ENTRIES = [
    {"kind": "income", "category": "Продажи вне CRM", "amount": 50000},
    {"kind": "income", "category": "Вложения владельца", "amount": 1_000_000},
    {"kind": "expense", "category": "Закуп цветов", "amount": 300000},
    {"kind": "expense", "category": "Упаковка и материалы", "amount": 40000},
    {"kind": "expense", "category": "Зарплата", "amount": 250000},
    {"kind": "expense", "category": "Налоги и взносы с ФОТ", "amount": 30000},
    {"kind": "expense", "category": "Налог с дохода", "amount": 20000},
    {"kind": "expense", "category": "Аренда", "amount": 150000},
    {"kind": "expense", "category": "Изъятие владельцем", "amount": 500000},
    {"kind": "expense", "category": "Аренда", "amount": 10000},
]


def test_pnl_golden():
    p = fin.pnl(1_000_000, ENTRIES)
    assert {k: v for k, v in p.items() if k != "by_category"} == {
        "revenue": 1000000, "other_income": 50000, "income": 1050000, "purchases": 340000, "gross_profit": 710000,
        "payroll": 280000, "taxes": 20000, "other_expenses": 160000, "expenses": 800000, "profit": 250000,
        "margin": 23.8, "owner_in": 1000000, "owner_out": 500000,
    }
    assert [(x["category"], x["amount"]) for x in p["by_category"]] == [
        ("Закуп цветов", 300000), ("Зарплата", 250000), ("Аренда", 160000), ("Упаковка и материалы", 40000),
        ("Налоги и взносы с ФОТ", 30000), ("Налог с дохода", 20000),
    ]


def test_pnl_edge_golden():
    assert fin.pnl(0, [])["margin"] == 0.0
    p = fin.pnl(100, [{"kind": "expense", "category": "Аренда", "amount": 300}])
    assert (p["profit"], p["margin"]) == (-200, -200.0)
