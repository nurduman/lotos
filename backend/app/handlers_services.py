"""Справочник услуг студии (PRD-3): оформление, сборка в коробку, доставка за город — с ценой.
Ведёт директор, менеджер видит список с ценами для заказа, флорист — только названия в заказе.
Себестоимость не хранится (решение владельца 26.12): прибыль и налоги справочник не меняет."""
from . import repo
from .errors import ApiError, Conflict
from .handlers import DIRECTOR, MANAGER, Ctx, route, uuid_ok


def _name(v) -> str:
    name = str(v or "").strip()
    if not name:
        raise ApiError(422, "validation", "Укажите название услуги", {"name": "Укажите название услуги"})
    if len(name) > 60:
        raise ApiError(422, "validation", "Название — не длиннее 60 символов", {"name": "Максимум 60 символов"})
    return name


def _price(v) -> int:
    try:
        p = int(str(v if v is not None else "").replace(" ", "").replace("\u00a0", "") or 0)
        if p < 0 or p > 10_000_000:
            raise ValueError
        return p
    except ValueError:
        raise ApiError(422, "validation", "Цена — целое число от 0 до 10 000 000 ₸", {"price": "Введите цену в тенге"})


@route("GET", "/api/services", roles=MANAGER)
async def services_list(c: Ctx):
    return {"services": await repo.list_services(c.s, active_only=c.query.get("active") == "1")}


@route("POST", "/api/services", roles=DIRECTOR)
async def services_add(c: Ctx):
    name, price = _name(c.body.get("name")), _price(c.body.get("price"))
    try:
        return 201, {"service": await repo.add_service(c.s, c.tid, name, price)}
    except Conflict:
        raise ApiError(409, "exists", f"Услуга «{name}» уже есть", {"name": "Такая услуга уже есть"})


@route("PATCH", "/api/services/{id}", roles=DIRECTOR)
async def services_patch(c: Ctx):
    b = c.body
    active = b.get("active")
    if active is not None and not isinstance(active, bool):
        raise ApiError(422, "validation", "Неверное значение")
    try:
        row = await repo.set_service(c.s, uuid_ok(c.params["id"]), name=_name(b["name"]) if "name" in b else None,
                                     price=_price(b["price"]) if "price" in b else None, active=active)
    except Conflict:
        raise ApiError(409, "exists", "Такая услуга уже есть", {"name": "Такая услуга уже есть"})
    if not row:
        raise ApiError(404, "not_found", "Услуга не найдена")
    return {"service": row}
