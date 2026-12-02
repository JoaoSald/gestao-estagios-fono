"""perfis_de_acesso (FASE 6)"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c3e5f70b21"
down_revision: Union[str, Sequence[str], None] = "9fd4120b1555"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE perfil_usuario RENAME VALUE 'consulta' TO 'docente'")
        op.execute("ALTER TYPE perfil_usuario ADD VALUE IF NOT EXISTS 'aluno'")

    op.execute("ALTER TABLE usuarios ALTER COLUMN perfil SET DEFAULT 'aluno'")

    op.add_column("usuarios", sa.Column("matricula", sa.String(), nullable=True))
    op.create_unique_constraint("uq_usuarios_matricula", "usuarios", ["matricula"])
    op.add_column("usuarios", sa.Column("ultimo_acesso", sa.TIMESTAMP(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("usuarios", "ultimo_acesso")
    op.drop_constraint("uq_usuarios_matricula", "usuarios", type_="unique")
    op.drop_column("usuarios", "matricula")

    op.execute("ALTER TABLE usuarios ALTER COLUMN perfil DROP DEFAULT")
    op.execute("ALTER TYPE perfil_usuario RENAME TO perfil_usuario_antigo")
    op.execute("CREATE TYPE perfil_usuario AS ENUM ('administrador', 'coordenacao', 'consulta')")
    op.execute(
        "ALTER TABLE usuarios ALTER COLUMN perfil TYPE perfil_usuario USING "
        "(CASE WHEN perfil::text IN ('administrador', 'coordenacao') "
        "THEN perfil::text ELSE 'consulta' END)::perfil_usuario"
    )
    op.execute("DROP TYPE perfil_usuario_antigo")
    op.execute("ALTER TABLE usuarios ALTER COLUMN perfil SET DEFAULT 'consulta'")
