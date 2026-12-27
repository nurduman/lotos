"""Флаги функций, группы экспериментов и правила продуктовых событий.

Флаг включается для студии записью в tenants.features, например:
  UPDATE tenants SET features = features || '{"parse_v2": true}' WHERE id = '...';
Группа эксперимента выводится из id студии (стабильно, без хранения), а запись
в tenants.features с тем же ключом её переопределяет.
"""
import hashlib
import hmac

from . import rules

# Флаги функций и значения по умолчанию (выключено, пока не прошли проверку)
FLAGS = {
    "parse_v2": False,      # Э1: новый разбор сообщения
    "form_draft": False,    # Э2: черновик формы и предупреждение при уходе
}

# Эксперименты со сплитом по студиям: ключ → варианты (первый — контроль).
# Э3 (чек-лист новой студии) закрыт 27.12: решение владельца — «Первые шаги» видят все новые студии (PRD-6).
EXPERIMENTS: dict[str, tuple[str, ...]] = {}


def group(exp: str, tenant_id: str) -> str:
    variants = EXPERIMENTS[exp]
    h = hashlib.sha256(f"{exp}:{tenant_id}".encode()).digest()
    return variants[int.from_bytes(h[:4], "big") % len(variants)]


def features(tenant_id: str, stored: dict | None) -> dict:
    stored = stored or {}
    out = {k: bool(stored.get(k, v)) for k, v in FLAGS.items()}
    for exp, variants in EXPERIMENTS.items():
        v = stored.get(exp)
        out[exp] = v if v in variants else group(exp, tenant_id)
    return out


# События, которые может присылать интерфейс: имя → {свойство: допустимые значения | тип}
CLIENT_EVENTS = {
    "form_started": {"form_id": "id", "form": ("new", "edit"), "via": ("paste", "typing", "repeat")},
    "draft_restored": {"form_id": "id", "form": ("new", "edit")},
    "leave_prompt": {"form_id": "id", "form": ("new", "edit"), "answer": ("stay", "leave")},
}
# События сервера (интерфейс их прислать не может): «Первые шаги» и приглашения — PRD-6
SERVER_EVENTS = {"order_saved", "order_edited", "studio_registered", "onboarding_step_done", "onboarding_hidden",
                 "invite_created", "invite_accepted", "password_reset"}


class BadEvent(ValueError):
    pass


def clean_event(name, props) -> dict:
    """Проверяет событие от интерфейса. Неизвестные имена и свойства отклоняются, а не молча пропускаются."""
    spec = CLIENT_EVENTS.get(name)
    if spec is None:
        raise BadEvent("name")
    if props is None:
        props = {}
    if not isinstance(props, dict) or len(props) > len(spec):
        raise BadEvent("props")
    out = {}
    for k, v in props.items():
        rule = spec.get(k)
        if rule is None:
            raise BadEvent(k)
        if rule == "id":
            if not isinstance(v, str) or not (8 <= len(v) <= 40) or not v.replace("-", "").isalnum():
                raise BadEvent(k)
        elif rule == "int":
            if not isinstance(v, int) or isinstance(v, bool) or not (0 <= v <= 1000):
                raise BadEvent(k)
        elif v not in rule:
            raise BadEvent(k)
        out[k] = v
    return out


def form_id(v) -> str | None:
    """form_id из тела запроса или None, если он не похож на идентификатор формы."""
    try:
        return clean_event("form_started", {"form_id": v})["form_id"]
    except BadEvent:
        return None


# ---------------- журнал разбора ----------------
def canon(field: str, value) -> str:
    """Каноническая форма значения для сравнения «что нашёл разбор» и «что сохранили»."""
    s = "" if value is None else str(value)
    if field == "phone":
        return rules.normalize_phone(s) or ""
    return " ".join(s.split()).lower()


def digests(secret: str, fields: dict) -> dict:
    key = hashlib.sha256(("parse-log:" + secret).encode()).digest()
    return {k: hmac.new(key, canon(k, v).encode(), "sha256").hexdigest()[:32] for k, v in fields.items()}


def compare(stored: dict, saved: dict, secret: str) -> tuple[list, list]:
    """(поля, сохранённые как нашёл разбор; поля, которые менеджер изменил)."""
    now = digests(secret, {k: saved.get(k) for k in stored})
    kept = sorted(k for k in stored if now[k] == stored[k])
    return kept, sorted(k for k in stored if k not in kept)
