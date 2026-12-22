"""Профили: получатели и важные даты (sql/011_profiles.sql)."""
import os
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "011_profiles.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
