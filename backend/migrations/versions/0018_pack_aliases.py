"""Уровни упаковки и другие названия позиций склада (sql/018_pack_aliases.sql)."""
import os
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "018_pack_aliases.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
