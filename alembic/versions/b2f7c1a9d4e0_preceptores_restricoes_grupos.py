"""preceptores, restricoes de local, grupos, cobertura e passagem de grupo"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b2f7c1a9d4e0"
down_revision: Union[str, Sequence[str], None] = "9f5f9cff6d42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

status_grupo = postgresql.ENUM(
    "em_andamento", "previsto", name="status_grupo", create_type=False
)


def upgrade() -> None:
    op.execute("CREATE TYPE status_grupo AS ENUM ('em_andamento', 'previsto')")

    op.create_table(
        "preceptores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nome", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    op.create_table(
        "restricoes_aluno_local",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("aluno_id", sa.Integer(),
                  sa.ForeignKey("alunos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("local_id", sa.Integer(),
                  sa.ForeignKey("locais.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("aluno_id", "local_id", name="uq_restricao_aluno_local"),
    )

    op.create_table(
        "grupos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ciclo_id", sa.Integer(),
                  sa.ForeignKey("ciclos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("local_id", sa.Integer(),
                  sa.ForeignKey("locais.id", ondelete="CASCADE"), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id"), nullable=False),
        sa.Column("onda", sa.Integer(), nullable=False),
        sa.Column("status", status_grupo, nullable=False),
        sa.Column("data_inicio", sa.Date(), nullable=False),
        sa.Column("data_fim", sa.Date(), nullable=False),
    )
    op.create_table(
        "grupo_alunos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("grupo_id", sa.Integer(),
                  sa.ForeignKey("grupos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aluno_id", sa.Integer(),
                  sa.ForeignKey("alunos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aviso", sa.String(), nullable=True),
        sa.UniqueConstraint("grupo_id", "aluno_id", name="uq_grupo_aluno"),
    )

    op.add_column("locais", sa.Column("preceptor_tipo", sa.String(), nullable=True))
    op.add_column("locais", sa.Column("preceptor_id", sa.Integer(), nullable=True))
    op.add_column("locais", sa.Column(
        "passagem_grupo", sa.Boolean(), nullable=False, server_default=sa.text("false")
    ))
    op.create_check_constraint(
        "ck_local_preceptor", "locais",
        "(preceptor_tipo IS NULL AND preceptor_id IS NULL) "
        "OR (preceptor_tipo IN ('externo', 'docente') AND preceptor_id IS NOT NULL)",
    )
    op.drop_column("locais", "preceptor")

    op.alter_column("afastamentos", "docente_id",
                    existing_type=sa.Integer(), nullable=True)
    op.add_column("afastamentos", sa.Column("preceptor_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_afastamentos_preceptor", "afastamentos", "preceptores",
        ["preceptor_id"], ["id"],
    )
    op.create_check_constraint(
        "ck_afast_pessoa", "afastamentos",
        "(docente_id IS NOT NULL) <> (preceptor_id IS NOT NULL)",
    )

    op.add_column("alunos", sa.Column("email", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("alunos", "email")

    op.drop_constraint("ck_afast_pessoa", "afastamentos", type_="check")
    op.drop_constraint("fk_afastamentos_preceptor", "afastamentos", type_="foreignkey")
    op.drop_column("afastamentos", "preceptor_id")
    op.alter_column("afastamentos", "docente_id",
                    existing_type=sa.Integer(), nullable=False)

    op.add_column("locais", sa.Column("preceptor", sa.String(), nullable=True))
    op.drop_constraint("ck_local_preceptor", "locais", type_="check")
    op.drop_column("locais", "passagem_grupo")
    op.drop_column("locais", "preceptor_id")
    op.drop_column("locais", "preceptor_tipo")

    op.drop_table("grupo_alunos")
    op.drop_table("grupos")
    op.drop_table("restricoes_aluno_local")
    op.drop_table("preceptores")

    op.execute("DROP TYPE status_grupo")
