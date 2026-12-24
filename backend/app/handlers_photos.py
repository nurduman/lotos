"""Фото готового букета (sql/016_photos.sql). Флорист снимает букет на телефон, менеджер видит фото в заказе и отправляет клиенту.
Браузер уменьшает снимок до 1600 px и пересохраняет в JPEG (без EXIF и геометки), сервер принимает только JPEG до PHOTO_MAX.
Файлы лежат в PHOTO_DIR/<студия>/<фото>.jpg; путь строится только из идентификаторов из базы, доступ — через запись с RLS."""
import os

from starlette.responses import Response

from .errors import ApiError
from .handlers import ANY, Ctx, _load, route

PHOTO_MAX = 800_000
PER_ORDER = 6
MANAGERS = ("manager", "director")


def _root(c: Ctx) -> str:
    if not c.settings.photo_dir:
        raise ApiError(503, "photos_off", "Фото включатся после переезда на свой сервер")
    return c.settings.photo_dir


def _path(root: str, tid: str, pid: str) -> str:
    return os.path.join(root, str(tid), f"{pid}.jpg")


async def _order(c: Ctx, oid: str) -> dict:
    o = await _load(c, oid)
    if c.user["role"] == "florist" and not (o["sent_rev"] > 0 and o["status"] in ("assembling", "ready")):
        raise ApiError(404, "not_found", "Заказ не найден или ещё не передан на сборку")
    return o


async def _list(c: Ctx, oid: str) -> list:
    return await c.s.fetch(
        "SELECT id, size, author_id, author_name, at FROM order_photos WHERE order_id = CAST(:o AS uuid) ORDER BY at", {"o": oid})


@route("GET", "/api/orders/{id}/photos", roles=ANY)
async def photos_list(c: Ctx):
    o = await _order(c, c.params["id"])
    return {"photos": await _list(c, o["id"]) if c.settings.photo_dir else [], "enabled": bool(c.settings.photo_dir), "max": PER_ORDER}


@route("POST", "/api/orders/{id}/photos", roles=ANY, raw=PHOTO_MAX)
async def photo_add(c: Ctx):
    root = _root(c)
    o = await _order(c, c.params["id"])
    if o["status"] == "cancelled":
        raise ApiError(409, "conflict", "Заказ отменён — фото не добавить")
    data = c.body.get("_raw") or b""
    if not c.body.get("_ctype", "").startswith("image/jpeg") or len(data) < 1000 or not data.startswith(b"\xff\xd8\xff"):
        raise ApiError(422, "validation", "Нужна фотография в формате JPEG", {"photo": "Сфотографируйте букет или выберите снимок"})
    n = await c.s.one("SELECT count(*) AS n FROM order_photos WHERE order_id = CAST(:o AS uuid)", {"o": o["id"]})
    if n["n"] >= PER_ORDER:
        raise ApiError(422, "validation", f"К заказу можно прикрепить до {PER_ORDER} фото", {"photo": "Удалите лишнее фото"})
    row = await c.s.one(
        "INSERT INTO order_photos (tenant_id, order_id, size, author_id, author_name) "
        "VALUES (app_tenant(), CAST(:o AS uuid), CAST(:n AS text)::int, CAST(:u AS uuid), :un) RETURNING id",
        {"o": o["id"], "n": len(data), "u": c.user["id"], "un": c.user["name"]})
    path = _path(root, c.tid, row["id"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:  # если запись в базу откатится, файл без записи никому не виден
        f.write(data)
    os.replace(tmp, path)
    return 201, {"photos": await _list(c, o["id"])}


async def _photo(c: Ctx) -> dict:
    row = await c.s.one("SELECT id, order_id, author_id FROM order_photos WHERE id = CAST(:p AS uuid)", {"p": c.params["pid"]})
    if not row:
        raise ApiError(404, "not_found", "Фото не найдено")
    await _order(c, row["order_id"])
    return row


@route("GET", "/api/photos/{pid}", roles=ANY)
async def photo_get(c: Ctx):
    root = _root(c)
    row = await _photo(c)
    try:
        with open(_path(root, c.tid, row["id"]), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise ApiError(404, "not_found", "Файл фото не найден")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@route("DELETE", "/api/photos/{pid}", roles=ANY)
async def photo_delete(c: Ctx):
    root = _root(c)
    row = await _photo(c)
    if not (set(c.user["roles"]) & set(MANAGERS)) and row["author_id"] != c.user["id"]:
        raise ApiError(403, "forbidden", "Удалить фото может автор или менеджер")
    await c.s.run("DELETE FROM order_photos WHERE id = CAST(:p AS uuid)", {"p": row["id"]})
    try:
        os.remove(_path(root, c.tid, row["id"]))
    except FileNotFoundError:
        pass
    return {"photos": await _list(c, row["order_id"])}
