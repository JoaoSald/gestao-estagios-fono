"""areas.ativa (área fora da oferta do ciclo)"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5d1e8f2a734"
down_revision: Union[str, Sequence[str], None] = "b7e2d9a4c513"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("areas", sa.Column("ativa", sa.Boolean(), nullable=False,
                                     server_default=sa.text("true")))


def downgrade() -> None:
    op.drop_column("areas", "ativa")
