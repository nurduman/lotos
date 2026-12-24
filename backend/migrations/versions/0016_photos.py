"""Фото готового букета (sql/016_photos.sql)."""
import os
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "sql", "016_photos.sql")
    with open(path, encoding="utf-8") as f:
        op.get_bind().exec_driver_sql(f.read().replace("%", "%%"))


def downgrade():
    raise RuntimeError("Откат не поддерживается в демо-версии")
