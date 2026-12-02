"""Trilha de auditoria — Nota Técnica 02/2026 (SETIC), item 7.4."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Index, Integer, String, TIMESTAMP, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

class Auditoria(Base):
    __tablename__ = "auditoria"
    __table_args__ = (
        Index("idx_auditoria_quando", "quando"),
        Index("idx_auditoria_usuario", "usuario_id", "quando"),
        Index("idx_auditoria_registro", "entidade", "registro_id"),
        Index("idx_auditoria_acao_email", "acao", "usuario_email", "quando"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    quando: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")
    )
    usuario_id: Mapped[int | None] = mapped_column(Integer)
    usuario_email: Mapped[str | None] = mapped_column(String)
    acao: Mapped[str] = mapped_column(String(32), nullable=False)
    entidade: Mapped[str | None] = mapped_column(String(64))
    registro_id: Mapped[str | None] = mapped_column(String(64))
    dados: Mapped[dict | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    rota: Mapped[str | None] = mapped_column(String(255))
