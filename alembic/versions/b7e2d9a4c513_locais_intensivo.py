"""locais_intensivo (família intensiva)"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7e2d9a4c513"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f70b21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("locais", sa.Column("intensivo_ancora_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_locais_intensivo_ancora_id_locais", "locais", "locais",
        ["intensivo_ancora_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_locais_intensivo_ancora_id_locais", "locais", type_="foreignkey")
    op.drop_column("locais", "intensivo_ancora_id")
