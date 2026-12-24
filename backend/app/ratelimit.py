"""Общий ограничитель запросов к API (docs/audit/RESILIENCE_AUDIT.md, R2, R6).

Скользящее окно в минуту (две минутные корзины). Счётчики — в памяти процесса: приложение работает одним
процессом uvicorn, поэтому это точно и бесплатно; при перезапуске счётчики обнуляются — для защиты от перегрузки
это допустимо (попытки входа и регистрации считаются отдельно, в базе, limits.py).

Ключи:
- сотрудник — по id из токена; демо-доступ общий на всех тестировщиков, поэтому для него — сотрудник + IP;
- адрес — все запросы с одного IP (вторая линия, если у злоумышленника много аккаунтов);
- без входа — по IP.
Тяжёлые запросы «стоят» больше единицы (COST), чтобы скрипт не загрузил сервер дорогими выборками.
"""
import math
import time

# лимиты в «единицах» за минуту; RATE_LIMIT_SCALE в окружении умножает все (тесты, особые случаи)
USER = 300
DEMO = 150
IP = 900
ANON = 60

COST = {
    "/api/fin/export": 10,
    "/api/fin/report": 5,
    "/api/fin/overview": 3,
    "/api/events": 3,
    "/api/notifications": 2,
    "/api/clients": 2,
    "/api/stock/moves": 2,
    "/api/orders/parse": 2,
    "POST /api/orders/{id}/photos": 5,  # загрузка фото (ключ с методом: просмотр списка — обычный)
}
ALL_ORDERS_COST = 5  # GET /api/orders?date=all
FREE = {"/api/health"}  # проверки доступности Render не считаем


def cost(method: str, path: str, query: dict) -> int:
    if path in FREE:
        return 0
    if method == "GET" and path == "/api/orders" and query.get("date") == "all":
        return ALL_ORDERS_COST
    return COST.get(f"{method} {path}") or COST.get(path, 1)


class Limiter:
    def __init__(self, scale: float = 1.0, clock=time.monotonic):
        self.scale, self.clock, self._b = scale, clock, {}

    def _take(self, key: str, units: int, limit: float, now: float) -> float:
        """Списывает units; возвращает 0, если можно, иначе сколько секунд подождать."""
        minute, frac = int(now // 60), (now % 60) / 60
        b = self._b.get(key)
        if b is None or b[0] < minute - 1:
            b = [minute, 0, 0]
        elif b[0] == minute - 1:
            b = [minute, 0, b[1]]
        used = b[2] * (1 - frac) + b[1]
        if used + units > limit:
            # через сколько секунд освободится место: старая корзина «утекает», новая начнётся с начала минуты
            need = used + units - limit
            wait = 60 - now % 60 if b[2] == 0 else min(60 - now % 60, need / max(b[2], 1) * 60)
            return max(1.0, wait)
        b[1] += units
        self._b[key] = b
        return 0.0

    def check(self, keys: list[tuple[str, float]], units: int) -> int:
        """keys — [(ключ, лимит в минуту)]. Сначала проверяем все, потом списываем: отказ не тратит лимит других ключей.
        Возвращает 0 или число секунд до повтора."""
        if units <= 0:
            return 0
        now = self.clock()
        if len(self._b) > 100_000:
            m = int(now // 60)
            self._b = {k: v for k, v in self._b.items() if v[0] >= m - 1}
        snapshot = {k: list(self._b[k]) if k in self._b else None for k, _ in keys}
        for key, limit in keys:
            wait = self._take(key, units, limit * self.scale, now)
            if wait:
                for k, v in snapshot.items():  # откатываем уже списанное по другим ключам
                    if v is None:
                        self._b.pop(k, None)
                    else:
                        self._b[k] = v
                return math.ceil(wait)
        return 0

    def keys(self, claims: dict | None, ip: str) -> list[tuple[str, float]]:
        if not claims:
            return [("anon|" + ip, ANON)]
        if claims.get("demo"):
            return [(f"demo|{claims['sub']}|{ip}", DEMO), ("ip|" + ip, IP)]
        return [("user|" + claims["sub"], USER), ("ip|" + ip, IP)]
