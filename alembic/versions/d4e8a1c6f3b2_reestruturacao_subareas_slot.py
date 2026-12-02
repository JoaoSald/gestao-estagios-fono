"""reestruturacao: sub-areas (area_mae/composta), fase 7|9_10, slot de 1 dia + horas_sessao"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4e8a1c6f3b2"
down_revision: Union[str, None] = "b2f7c1a9d4e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE fase_area RENAME VALUE '5' TO '7'")
    op.execute("ALTER TYPE fase_area RENAME VALUE '6_7' TO '9_10'")

    op.add_column("areas", sa.Column(
        "composta", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("areas", sa.Column("area_mae_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_areas_area_mae", "areas", "areas", ["area_mae_id"], ["id"])

    op.add_column("locais", sa.Column("horas_sessao", sa.Float(), nullable=True))
    op.drop_table("locais_dias")


def downgrade() -> None:
    op.create_table(
        "locais_dias",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("local_id", sa.Integer(), nullable=False),
        sa.Column("dia_semana",
                  postgresql.ENUM(name="dia_semana_tipo", create_type=False), nullable=False),
        sa.ForeignKeyConstraint(["local_id"], ["locais.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("local_id", "dia_semana", name="uq_local_dia"),
    )
    op.drop_column("locais", "horas_sessao")

    op.drop_constraint("fk_areas_area_mae", "areas", type_="foreignkey")
    op.drop_column("areas", "area_mae_id")
    op.drop_column("areas", "composta")

    op.execute("ALTER TYPE fase_area RENAME VALUE '9_10' TO '6_7'")
    op.execute("ALTER TYPE fase_area RENAME VALUE '7' TO '5'")
