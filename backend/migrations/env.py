"""Alembic: миграции выполняет владелец БД (MIGRATE_DATABASE_URL), а не роль приложения crm_app."""
import os
from alembic import context
from sqlalchemy import create_engine

url = os.environ["MIGRATE_DATABASE_URL"].replace("postgresql+asyncpg", "postgresql+psycopg2")
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg2://", 1)

with create_engine(url).connect() as conn:
    context.configure(connection=conn, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
