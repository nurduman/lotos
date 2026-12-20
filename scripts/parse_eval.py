"""Оценка разбора сообщения на эталонном наборе (Э1, ворота релиза).

  python3 scripts/parse_eval.py                 # отчёт по набору backend/tests/data/parse_corpus.jsonl
  python3 scripts/parse_eval.py --gate          # код выхода 1, если не пройдены ворота релиза
  python3 scripts/parse_eval.py --corpus my.jsonl -v

Строка набора: {"id", "source", "today": "ГГГГ-ММ-ДД", "text", "expect": {поле: значение}}.
Сравнение без учёта регистра и лишних пробелов, телефон — в нормализованном виде.

Ворота релиза: время верно в 100% сообщений, где оно есть; ни одного неверного поля с меткой «из чата»;
точность по полям ≥ 90%.
"""
import argparse
import json
import os
import sys
from datetime import date

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend")
sys.path.insert(0, ROOT)
from app.domain import rules  # noqa: E402
from app.domain.experiments import canon  # noqa: E402

DEFAULT = os.path.join(ROOT, "tests", "data", "parse_corpus.jsonl")


def evaluate(path: str) -> dict:
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    res = {"messages": len(rows), "fields": 0, "correct": 0, "missed": 0, "wrong": 0, "wrong_chat": 0,
           "time_total": 0, "time_ok": 0, "by_field": {}, "cases": []}
    for r in rows:
        out = rules.parse_message(r["text"], date.fromisoformat(r["today"]))
        f, tags = out["fields"], out["tags"]
        case = {"id": r["id"], "errors": []}
        for k, want in r["expect"].items():
            bf = res["by_field"].setdefault(k, {"total": 0, "correct": 0})
            bf["total"] += 1
            res["fields"] += 1
            got = f.get(k)
            if k == "due_time":
                res["time_total"] += 1
            if got is not None and canon(k, got) == canon(k, want):
                res["correct"] += 1
                bf["correct"] += 1
                if k == "due_time":
                    res["time_ok"] += 1
            elif got is None:
                res["missed"] += 1
                case["errors"].append(f"{k}: не найдено (ждали «{want}»)")
            else:
                res["wrong"] += 1
                bad_chat = tags.get(k) == "chat"
                res["wrong_chat"] += bad_chat
                case["errors"].append(f"{k}: «{got}» вместо «{want}»{' — помечено «из чата»' if bad_chat else ''}")
        res["cases"].append(case)
    res["accuracy"] = res["correct"] / res["fields"] if res["fields"] else 0.0
    res["time_accuracy"] = res["time_ok"] / res["time_total"] if res["time_total"] else 1.0
    res["gate"] = res["time_accuracy"] == 1.0 and res["wrong_chat"] == 0 and res["accuracy"] >= 0.9
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", default=DEFAULT)
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("-v", action="store_true", help="показать ошибки по каждому сообщению")
    a = ap.parse_args()
    r = evaluate(a.corpus)
    print(f"Сообщений: {r['messages']}, полей: {r['fields']}")
    print(f"Точность по полям: {r['accuracy']:.1%}  (верно {r['correct']}, не найдено {r['missed']}, неверно {r['wrong']})")
    print(f"Время верно: {r['time_ok']} из {r['time_total']} ({r['time_accuracy']:.0%})")
    print(f"Неверных полей с меткой «из чата»: {r['wrong_chat']}")
    print("По полям: " + ", ".join(f"{k} {v['correct']}/{v['total']}" for k, v in sorted(r["by_field"].items())))
    if a.v:
        for c in r["cases"]:
            if c["errors"]:
                print(f"  {c['id']}: " + "; ".join(c["errors"]))
    print("Ворота релиза: " + ("пройдены" if r["gate"] else "НЕ пройдены"))
    if a.gate and not r["gate"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
