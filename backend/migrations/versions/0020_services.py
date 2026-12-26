"""Справочник услуг с ценой, услуги в заказе (sql/020_services.sql)."""
import os
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "020_services.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
