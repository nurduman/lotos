"""Точка входа: оболочка FastAPI вокруг проверенного Starlette-ядра (app.web).

FastAPI построен на Starlette, поэтому ядро монтируется целиком; /docs отдаёт служебную информацию.
Запуск: uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import logging

from fastapi import FastAPI

from .config import Settings
from .db import SaDatabase
from .web import build_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = Settings()
settings.validate()
core = build_app(SaDatabase(settings.database_url), settings)

app = FastAPI(title="Цветочная CRM", docs_url=None, redoc_url=None, openapi_url=None, lifespan=core.router.lifespan_context)
app.mount("/", core)
