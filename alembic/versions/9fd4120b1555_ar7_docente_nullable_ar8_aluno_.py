"""ar7_docente_nullable_ar8_aluno_prioridade"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9fd4120b1555'
down_revision: Union[str, Sequence[str], None] = 'f3b8c1d4e6a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('alunos', sa.Column('prioridade', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.alter_column('locais', 'docente_id',
               existing_type=sa.INTEGER(),
               nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column('locais', 'docente_id',
               existing_type=sa.INTEGER(),
               nullable=False)
    op.drop_column('alunos', 'prioridade')
