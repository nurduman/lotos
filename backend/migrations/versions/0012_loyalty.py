"""Скидки и бонусы, движения склада по заказу (sql/012_loyalty.sql)."""
import os
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "012_loyalty.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
