"""Первые шаги новой студии: приглашения, сброс пароля, чек-лист (sql/023_first_steps.sql)."""
import os
from alembic import op

revision = "0023"
down_revision = "0022"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "023_first_steps.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
