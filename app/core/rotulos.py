"""Rótulos pt-BR (com acento) dos valores de enum exibidos na interface."""
from __future__ import annotations

import enum

ROTULOS: dict[str, str] = {
    "manha": "Manhã",
    "tarde": "Tarde",
    "integral": "Integral",
    "noite": "Noite",
    "segunda": "Segunda",
    "terca": "Terça",
    "quarta": "Quarta",
    "quinta": "Quinta",
    "sexta": "Sexta",
    "sabado": "Sábado",
    "domingo": "Domingo",
    "7": "7º",
    "9_10": "9º/10º",
    "rascunho": "Rascunho",
    "encerrado": "Encerrado",
    "em_andamento": "Em andamento",
    "concluida": "Concluída",
    "interrompida": "Interrompida",
    "incompleta": "Incompleta",
    "ativa": "Ativa",
    "cancelada": "Cancelada",
    "prevista": "Prevista",
    "cumprida": "Cumprida",
    "remanejada": "Remanejada",
    "previsto": "Previsto",
    "ferias": "Férias",
    "licenca": "Licença",
    "outro": "Outro",
    "academico": "Acadêmico",
    "feriado": "Feriado",
    "reuniao": "Reunião",
    "recesso": "Recesso",
    "manual": "Manual",
    "google": "Google Calendar",
    "api_feriados": "Feriado (API)",
    "ciclo": "Ciclo",
    "edicao": "Edição",
    "remanejo": "Remanejo",
    "sync": "Sincronização",
    "ciclo_completo": "Ciclo completo",
    "pendente": "Pendente",
    "administrador": "Administrador",
    "coordenacao": "Coordenação",
    "docente": "Docente",
    "aluno": "Aluno",
}


def rotulo(valor) -> str:
    """Texto de tela de um valor de enum. Aceita o membro do enum ou o `.value`."""
    if valor is None:
        return ""
    if isinstance(valor, enum.Enum):
        valor = valor.value
    v = str(valor)
    if v in ROTULOS:
        return ROTULOS[v]
    return v.replace("_", " ").capitalize()


def opcoes(py_enum: type[enum.Enum]) -> list[tuple[str, str]]:
    """`[(valor, rótulo)]` de um enum, na ordem de declaração — para os selects."""
    return [(m.value, rotulo(m.value)) for m in py_enum]
