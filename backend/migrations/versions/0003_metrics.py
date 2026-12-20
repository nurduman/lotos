"""Замеры для продуктовых экспериментов (sql/003_metrics.sql)."""
import os
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "003_metrics.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
