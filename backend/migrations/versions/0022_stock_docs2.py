"""Дата и отмена накладной, горизонт резерва, отчёт «Потери» (sql/022_stock_docs2.sql)."""
import os
from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "022_stock_docs2.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
