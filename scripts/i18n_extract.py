"""Собирает русские строки интерфейса для словарей перевода (frontend/i18n/*.js).

Источники: frontend/app.js и index.html (текст между тегами и атрибуты placeholder/title/aria-label/alt/label),
сообщения сервера (строки и f-строки в backend/app/*.py). Вставки ${...} и {...} превращаются в {} — шаблон,
куда при переводе подставляется исходное значение (числа, имена) или его собственный перевод.

  npm i --prefix /tmp/acorn acorn acorn-walk                   # один раз: парсер JS
  python3 scripts/i18n_extract.py > /tmp/ru_keys.txt          # все ключи
  python3 scripts/i18n_extract.py --missing kk                 # ключи без перевода в frontend/i18n/kk.js
"""
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
CYR = re.compile(r"[А-Яа-яЁё]")
ATTR = re.compile(r'\b(?:placeholder|title|aria-label|alt|data-i18n)="([^"]*)"')


def pieces(text):
    """Текст литерала → куски для словаря: текст между тегами и значения атрибутов."""
    res = [a for a in ATTR.findall(text)]
    # текст вне тегов; вставка \x00 может быть тегом целиком — тогда она просто разделяет
    no_tags = re.sub(r"<[^>]*>", "\x01", text)
    for seg in no_tags.split("\x01"):
        res.append(seg)
    return res


def norm(s):
    s = s.replace("&nbsp;", " ").replace("&mdash;", "—").replace("&laquo;", "«").replace("&raquo;", "»")
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("\x00", "{}")
    s = re.sub(r"^(?:\{\}\s*)+", "", s)  # вставки по краям не нужны в ключе — их переводит свой узел
    s = re.sub(r"(?:\s*\{\})+$", "", s)
    s = s.strip(" ·,:;")
    return s


def node_literals(path):
    import subprocess
    env = {**os.environ, "NODE_PATH": os.environ.get("NODE_PATH", "/tmp/acorn/node_modules")}
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "i18n_literals.cjs"), path], capture_output=True, text=True, env=env)
    if r.returncode:
        raise SystemExit("нужен acorn: npm i --prefix /tmp/acorn acorn acorn-walk\n" + r.stderr)
    return [(x["k"], x["t"]) for x in json.loads(r.stdout)]


def frontend_keys():
    keys = set()
    for f in ("frontend/app.js",):
        for kind, t in node_literals(os.path.join(ROOT, f)):
            if not CYR.search(t):
                continue
            for p in pieces(t) if ("<" in t or kind == "tpl") else [t]:
                k = norm(p)
                if useful(k):
                    keys.add(k)
    html = open(os.path.join(ROOT, "frontend/index.html"), encoding="utf-8").read()
    for p in pieces(html):
        k = norm(p)
        if CYR.search(k):
            keys.add(k)
    return keys


SKIP_PY = {"seed.py"}  # демо-данные — это данные студии, а не интерфейс
CODEISH = re.compile(r"\\|\(\?|\^|\$\)|\[\^|=>|\bconst\b")


def useful(k):
    return bool(CYR.search(k.replace("{}", ""))) and not CODEISH.search(k) and len(k) <= 600


PY_STR = re.compile(r'''(f?)("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')''')


def backend_keys():
    keys = set()
    base = os.path.join(ROOT, "backend/app")
    files = [os.path.join(base, x) for x in os.listdir(base) if x.endswith(".py")]
    files += [os.path.join(base, "domain", x) for x in os.listdir(os.path.join(base, "domain")) if x.endswith(".py")]
    files = [f for f in files if os.path.basename(f) not in SKIP_PY]
    for path in files:
        for line in open(path, encoding="utf-8"):
            code = line.split("  #")[0] if "  #" in line else line
            if code.strip().startswith("#") or '"""' in code:
                continue
            if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE|COMMENT)\b", code):
                continue
            for f, lit in PY_STR.findall(code):
                t = lit[1:-1]
                if not CYR.search(t):
                    continue
                if f:
                    t = re.sub(r"\{[^{}]*\}", "\x00", t)
                t = t.replace('\\"', '"').replace("\\'", "'")
                k = norm(t)
                if useful(k):
                    keys.add(k)
    return keys


def load_dict(lang):
    path = os.path.join(ROOT, "frontend", "i18n", f"{lang}.js")
    if not os.path.exists(path):
        return {}
    src = open(path, encoding="utf-8").read()
    body = src[src.index("{", src.index("I18N_DICT")): src.rindex("}") + 1]
    return json.loads(body)


if __name__ == "__main__":
    keys = frontend_keys() | backend_keys()
    if len(sys.argv) > 2 and sys.argv[1] == "--missing":
        d = load_dict(sys.argv[2])
        keys = {k for k in keys if k not in d}
    for k in sorted(keys):
        print(k)
    print(f"# ключей: {len(keys)}", file=sys.stderr)
