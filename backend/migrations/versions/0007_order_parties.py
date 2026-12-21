"""Заказчик, получатель, доставка и предоплата (sql/007_order_parties.sql)."""
import os
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "007_order_parties.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
