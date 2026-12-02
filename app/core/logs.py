"""Log da aplicação em stdout (padrão de contêiner — quem coleta é a infraestrutura)."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

from app.core.config import settings

_CAMPOS_PADRAO = set(vars(logging.LogRecord("", 0, "", 0, "", None, None)))


class FormatadorJson(logging.Formatter):
    """Uma linha JSON por evento. Campos extras (`extra={...}`) entram no objeto."""

    def format(self, record: logging.LogRecord) -> str:
        corpo = {
            "quando": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": record.getMessage(),
        }
        for chave, valor in vars(record).items():
            if chave not in _CAMPOS_PADRAO and not chave.startswith("_"):
                corpo[chave] = valor
        if record.exc_info:
            corpo["excecao"] = self.formatException(record.exc_info)
        return json.dumps(corpo, ensure_ascii=False, default=str)


class FormatadorTexto(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        extras = " ".join(
            f"{k}={v}" for k, v in vars(record).items()
            if k not in _CAMPOS_PADRAO and not k.startswith("_")
        )
        base = super().format(record)
        return f"{base} {extras}".rstrip()


_configurado = False


def configurar_logs() -> None:
    """Idempotente: chamado na montagem do app e pelos scripts."""
    global _configurado
    if _configurado:
        return
    handler = logging.StreamHandler(sys.stdout)
    if settings.LOG_FORMATO == "json":
        handler.setFormatter(FormatadorJson())
    else:
        handler.setFormatter(FormatadorTexto("%(asctime)s %(levelname)s %(name)s %(message)s"))
    raiz = logging.getLogger("estagios")
    raiz.handlers[:] = [handler]
    raiz.setLevel(settings.LOG_LEVEL)
    raiz.propagate = False
    _configurado = True


def logger(nome: str) -> logging.Logger:
    return logging.getLogger(f"estagios.{nome}")
