"""Configurações da aplicação — lidas de variáveis de ambiente (ou do .env em dev)."""
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

SECRET_KEY_PADRAO_DEV = "dev-inseguro-trocar"
SECRET_KEY_MIN_CARACTERES = 32

# Espelha PerfilUsuario; importar app.models daqui criaria ciclo de import.
TODOS_OS_PERFIS = "administrador,coordenacao,docente,aluno"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str

    APP_ENV: Literal["dev", "prod"] = "dev"

    SECRET_KEY: str = SECRET_KEY_PADRAO_DEV
    SESSAO_HORAS: int = 12

    PERFIS_PERMITIDOS: str = "coordenacao,administrador"
    MAX_USUARIOS_ATIVOS: int | None = None

    LOGIN_MAX_TENTATIVAS: int = 5
    LOGIN_JANELA_MINUTOS: int = 15

    EXPOR_DOCS_API: bool | None = None

    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    LOG_FORMATO: Literal["json", "texto"] = "json"

    @property
    def em_producao(self) -> bool:
        """Cookie `secure`, CORS fechado e afins dependem disto — um lugar só."""
        return self.APP_ENV == "prod"

    @property
    def perfis_permitidos(self) -> frozenset[str]:
        return frozenset(p.strip() for p in self.PERFIS_PERMITIDOS.split(",") if p.strip())

    @property
    def max_usuarios_ativos(self) -> int:
        """Teto efetivo (0 = sem teto)."""
        if self.MAX_USUARIOS_ATIVOS is not None:
            return self.MAX_USUARIOS_ATIVOS
        return 1 if self.em_producao else 0

    @property
    def expor_docs_api(self) -> bool:
        if self.EXPOR_DOCS_API is not None:
            return self.EXPOR_DOCS_API
        return not self.em_producao

    @model_validator(mode="after")
    def _validar_producao(self) -> "Settings":
        """Falha CEDO (na subida) em vez de rodar inseguro em produção."""
        validos = set(TODOS_OS_PERFIS.split(","))
        desconhecidos = self.perfis_permitidos - validos
        if desconhecidos:
            raise ValueError(
                f"PERFIS_PERMITIDOS tem perfil inexistente: {sorted(desconhecidos)}. "
                f"Válidos: {sorted(validos)}."
            )
        if not self.perfis_permitidos:
            raise ValueError("PERFIS_PERMITIDOS não pode ser vazio.")
        if self.LOGIN_MAX_TENTATIVAS < 1 or self.LOGIN_JANELA_MINUTOS < 1:
            raise ValueError("LOGIN_MAX_TENTATIVAS e LOGIN_JANELA_MINUTOS devem ser ≥ 1.")

        if self.em_producao:
            if (self.SECRET_KEY == SECRET_KEY_PADRAO_DEV
                    or len(self.SECRET_KEY) < SECRET_KEY_MIN_CARACTERES):
                raise ValueError(
                    "SECRET_KEY ausente, de exemplo ou curta demais para APP_ENV=prod "
                    f"(mínimo {SECRET_KEY_MIN_CARACTERES} caracteres). Gere com: "
                    "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
                )
        return self


settings = Settings()
