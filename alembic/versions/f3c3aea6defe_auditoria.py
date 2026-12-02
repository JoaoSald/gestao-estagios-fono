"""auditoria — trilha de acessos e operações (Nota Técnica 02/2026 — SETIC, item 7.4)"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'f3c3aea6defe'
down_revision: Union[str, Sequence[str], None] = 'c5d1e8f2a734'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('auditoria',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('quando', sa.TIMESTAMP(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=True),
    sa.Column('usuario_email', sa.String(), nullable=True),
    sa.Column('acao', sa.String(length=32), nullable=False),
    sa.Column('entidade', sa.String(length=64), nullable=True),
    sa.Column('registro_id', sa.String(length=64), nullable=True),
    sa.Column('dados', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('rota', sa.String(length=255), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_auditoria'))
    )
    op.create_index('idx_auditoria_acao_email', 'auditoria', ['acao', 'usuario_email', 'quando'], unique=False)
    op.create_index('idx_auditoria_quando', 'auditoria', ['quando'], unique=False)
    op.create_index('idx_auditoria_registro', 'auditoria', ['entidade', 'registro_id'], unique=False)
    op.create_index('idx_auditoria_usuario', 'auditoria', ['usuario_id', 'quando'], unique=False)
    op.execute("""
        CREATE FUNCTION auditoria_somente_inclusao() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'auditoria: linhas nao podem ser alteradas';
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_auditoria_somente_inclusao
        BEFORE UPDATE ON auditoria
        FOR EACH ROW EXECUTE FUNCTION auditoria_somente_inclusao();
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER IF EXISTS trg_auditoria_somente_inclusao ON auditoria")
    op.execute("DROP FUNCTION IF EXISTS auditoria_somente_inclusao()")
    op.drop_index('idx_auditoria_usuario', table_name='auditoria')
    op.drop_index('idx_auditoria_registro', table_name='auditoria')
    op.drop_index('idx_auditoria_quando', table_name='auditoria')
    op.drop_index('idx_auditoria_acao_email', table_name='auditoria')
    op.drop_table('auditoria')
