"""Касса: поступления по заказам и сверка с отчётом кассы (sql/015_cash.sql)."""
import os
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "015_cash.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
