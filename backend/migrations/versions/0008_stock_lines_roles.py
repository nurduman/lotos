"""Каналы студии, совмещение ролей, состав заказа из склада (sql/008_stock_lines_roles.sql)."""
import os
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "008_stock_lines_roles.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
