"""Загрузка заказов из площадок (Kaspi) (sql/009_integrations.sql)."""
import os
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "009_integrations.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
