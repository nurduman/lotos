"""Схема, RLS, функции (sql/001_init.sql)."""
import os
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "001_init.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
