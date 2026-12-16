"""Роль «директор» и финансовый модуль (sql/002_finance.sql)."""
import os
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "002_finance.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
