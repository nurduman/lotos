"""Идемпотентность создания заказа и финансовых операций (sql/004_idempotency.sql)."""
import os
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "004_idempotency.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
