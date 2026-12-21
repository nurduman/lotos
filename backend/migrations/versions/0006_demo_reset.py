"""Ежедневный сброс демо-студии (sql/006_demo_reset.sql)."""
import os
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "006_demo_reset.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
