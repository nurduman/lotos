"""Счётчики попыток входа в БД (sql/005_auth_attempts.sql)."""
import os
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "005_auth_attempts.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
