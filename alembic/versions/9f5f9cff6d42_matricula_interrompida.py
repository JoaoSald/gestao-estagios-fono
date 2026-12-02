"""matricula interrompida"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9f5f9cff6d42'
down_revision: Union[str, Sequence[str], None] = '7119aa16f4e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE status_matricula ADD VALUE IF NOT EXISTS 'interrompida'")
    op.add_column('matriculas', sa.Column('motivo_interrupcao', sa.String(), nullable=True))
    op.add_column('matriculas', sa.Column('data_interrupcao', sa.Date(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('matriculas', 'data_interrupcao')
    op.drop_column('matriculas', 'motivo_interrupcao')
