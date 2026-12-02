"""Healthcheck — confirma que a API está no ar e que o banco responde."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db

router = APIRouter(tags=["infra"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    """Ping simples: responde a aplicação e testa a conexão com o Postgres."""
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:  # pragma: no cover - só sinaliza indisponibilidade
        db_status = "erro"
    if db_status != "ok":
        return JSONResponse(status_code=503, content={"status": "erro", "db": db_status})
    return {"status": "ok", "db": db_status}
