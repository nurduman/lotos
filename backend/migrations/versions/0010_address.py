"""Структурированный адрес доставки (sql/010_address.sql)."""
import os
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "010_address.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
