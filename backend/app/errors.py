class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.fields, self.extra = status, code, message, fields or {}, extra or {}


class Conflict(Exception):
    """Нарушение уникальности/ограничения в БД."""


class DbUnavailable(Exception):
    """БД недоступна или превышен таймаут запроса."""
