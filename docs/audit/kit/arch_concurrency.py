"""Проверка параллельной обработки на ЛОКАЛЬНОМ стенде (127.0.0.1:8765, своя БД crm_test)."""
import json, urllib.request, concurrent.futures as cf, datetime, random

BASE = "http://127.0.0.1:8765/api"


def call(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def par(n, fn):
    with cf.ThreadPoolExecutor(n) as ex:
        return list(ex.map(lambda i: fn(i), range(n)))


out = {}
mgr = call("POST", "/auth/demo", {"role": "manager"})[1]["token"]
dirt = call("POST", "/auth/demo", {"role": "director"})[1]["token"]
tomorrow = (datetime.date.today() + datetime.timedelta(days=random.randint(3, 60))).isoformat()
tag = random.randint(100, 999)

# A. 8 одинаковых заказов одновременно (двойной тап / два менеджера)
same = {"name": f"Гонка {tag}", "phone": f"+7701{random.randint(1000000, 9999999)}", "addr": f"ул. Гоночная {tag}", "due_date": tomorrow,
        "due_time": "15:00", "items": "Розы 5 шт", "price": 10000, "channel": "WhatsApp"}
res = par(8, lambda i: call("POST", "/orders", same, mgr))
out["A_same_order_x8_statuses"] = sorted(r[0] for r in res)

# B. 30 разных заказов одновременно: номера уникальны и без пропусков
res = par(30, lambda i: call("POST", "/orders", {**same, "name": f"Нумерация {tag}-{i}", "addr": f"мкр. Тест {tag}-{i}", "phone": f"+7702{random.randint(1000000, 9999999)}", "due_time": f"{8 + i % 12:02d}:{(i * 7) % 60:02d}"}, mgr))
nums = sorted(r[1]["order"]["number"] for r in res if r[0] == 201)
out["B_parallel_30_created"] = len(nums)
out["B_unique"] = len(set(nums)) == len(nums)
out["B_contiguous"] = nums == list(range(nums[0], nums[0] + len(nums))) if nums else None
out["B_statuses"] = sorted({r[0] for r in res})

# C. Потерянное обновление: A открыл форму, B поменял цену, A сохранил свою (старую) форму с новым комментарием
st, r = call("POST", "/orders", {**same, "name": f"Правка {tag}", "phone": f"+7703{random.randint(1000000, 9999999)}", "due_time": "19:10", "addr": "пр. Достык 5", "confirm_duplicate": True}, mgr)
o = r["order"]
form_a = {k: o[k] for k in ("name", "phone", "addr", "due_date", "due_time", "items", "pack", "card", "comment", "channel", "pay", "price")}
call("PATCH", f"/orders/{o['id']}", {"price": 25000}, mgr)                       # менеджер B
call("PATCH", f"/orders/{o['id']}", {**form_a, "comment": "Позвонить заранее"}, mgr)  # менеджер A, устаревшая форма
final = call("GET", f"/orders/{o['id']}", None, mgr)[1]["order"]
out["C_price_after_B_then_stale_A"] = final["price"]

# D. Два одновременных «Отметить уплату налога»
before = call("GET", "/fin/taxes?period=half", None, dirt)[1]["paid"]
res = par(2, lambda i: call("POST", "/fin/taxes/pay", {"period": "half", "amount": 1111}, dirt))
after = call("GET", "/fin/taxes?period=half", None, dirt)[1]["paid"]
out["D_tax_pay_x2_statuses"] = [r[0] for r in res]
out["D_tax_paid_delta"] = after - before

# E. Две одновременные выплаты одной зарплаты
pr = call("GET", "/fin/payroll", None, dirt)[1]
if not any(r.get("saved") for r in pr["rows"]):
    call("POST", "/fin/payroll/accrue", {"items": [{"staff_id": r["staff_id"]} for r in pr["rows"]]}, dirt)
    pr = call("GET", "/fin/payroll", None, dirt)[1]
acc = [r for r in pr["rows"] if r.get("saved") and r["status"] == "accrued"]
if acc:
    pid = acc[0]["id"]
    res = par(2, lambda i: call("POST", f"/fin/payroll/{pid}/pay", {}, dirt))
    out["E_payroll_pay_x2_statuses"] = sorted(r[0] for r in res)
    # E2. удаление начисления после выплаты
    out["E2_delete_paid"] = call("DELETE", f"/fin/payroll/{pid}", None, dirt)[0]

# F. Два одновременных списания всего остатка
stock = call("GET", "/stock", None, mgr)[1]["items"]
it = max(stock, key=lambda x: x["qty"])
res = par(2, lambda i: call("POST", f"/stock/{it['id']}/writeoff", {"qty": it["qty"], "reason": "Проверка гонки"}, mgr))
out["F_writeoff_all_x2_statuses"] = sorted(r[0] for r in res)
out["F_qty_after"] = next(x for x in call("GET", "/stock", None, mgr)[1]["items"] if x["id"] == it["id"])["qty"]

# G. Двойная проводка постоянного платежа
rec = call("GET", "/fin/recurring", None, dirt)[1]["items"]
todo = [r for r in rec if r["active"] and not r["posted_id"]]
if todo:
    res = par(2, lambda i: call("POST", f"/fin/recurring/{todo[0]['id']}/post", {}, dirt))
    out["G_recurring_post_x2_statuses"] = sorted(r[0] for r in res)

print(json.dumps(out, ensure_ascii=False, indent=1))
