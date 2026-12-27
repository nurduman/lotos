"""Повторные продажи и возврат из «Выполнен» (sql/021_repeat_reopen.sql)."""
import os
from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "021_repeat_reopen.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
