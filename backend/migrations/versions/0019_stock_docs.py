"""Накладная с ценами, акт списания, резерв, минус по складу (sql/019_stock_docs.sql)."""
import os
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "019_stock_docs.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
