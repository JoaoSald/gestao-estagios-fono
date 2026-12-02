"""grade-primeiro: status_matricula 'incompleta' + grupo_alunos.fixado"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3b8c1d4e6a2"
down_revision: Union[str, Sequence[str], None] = "d4e8a1c6f3b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE status_matricula ADD VALUE IF NOT EXISTS 'incompleta'")
    op.add_column(
        "grupo_alunos",
        sa.Column("fixado", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("grupo_alunos", "fixado")
