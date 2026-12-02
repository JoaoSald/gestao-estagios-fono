"""Fase 1 — Materialização do molde (§4)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rotulos import rotulo
from app.models.ciclo import Ciclo
from app.models.local import Local
from app.services.motor.calendario import (
    IDX_DIA, ContextoCalendario, horas_sessao, ocorrencias_dia,
)


@dataclass
class Caixa:
    """Vaga de onda: uma corrida completa de um grupo numa área (§2)."""
    local: Local
    area_id: int
    onda: int
    datas: list[date]
    data_inicio: date
    data_fim: date
    capacidade: int
    horas: float
    ocupantes: list[int] = field(default_factory=list)
    fixos: set[int] = field(default_factory=set)
    familia: tuple = ()
    locais: tuple = field(init=False, repr=False, compare=False)
    _por_dia: dict = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.locais = tuple(self.familia) if self.familia else (self.local,)
        self._por_dia = {IDX_DIA[l.dia_semana]: l for l in self.locais}

    @property
    def intensiva(self) -> bool:
        return bool(self.familia)

    def local_em(self, d: date) -> Local:
        """O dia (local) da família em que cai a data `d`; slot comum → o próprio local."""
        return self._por_dia.get(d.weekday(), self.local)

    @property
    def vaga(self) -> int:
        return self.capacidade - len(self.ocupantes)

    def tem_vaga(self) -> bool:
        return len(self.ocupantes) < self.capacidade


@dataclass
class LocalSemGrupo:
    """Slot ativo que não fecha NENHUM grupo no ciclo — capacidade perdida (§4 passo 5)."""
    local_id: int
    area_id: int
    campo: str
    unidade: str | None
    dia: str
    turno: str
    hora_inicio: time
    hora_fim: time
    encontros: int
    ocorrencias: int
    viaveis: int
    horas_sessao: float
    passagem_grupo: bool
    causa: str
    quando: str = ""

    @property
    def faltam(self) -> int:
        """Quantas datas faltam para fechar um grupo (0 quando a causa é outra)."""
        return max(0, self.encontros - self.viaveis)

    @property
    def bloqueadas(self) -> int:
        """Datas perdidas para feriado/afastamento/indisponibilidade."""
        return max(0, self.ocorrencias - self.viaveis)

    @property
    def sugerido(self) -> int:
        """Maior nº de encontros que ainda fecha 1 grupo neste slot."""
        return self.viaveis


def mensagem(p: LocalSemGrupo, nome_area: str) -> str:
    """Aviso em prosa (pt-BR) derivado do diagnóstico — usado nas listas de `avisos`."""
    onde = f"{nome_area} — {p.campo}"
    if p.causa == "sem_docente":
        return f"{onde} ({p.dia}) sem docente — pulado."
    onde = f"{onde} ({p.quando or f'{p.dia}/{p.turno}'})"
    if p.causa == "encontros_invalidos":
        return f"{onde}: número de encontros inválido ({p.encontros}) — nenhum grupo gerado."
    return (
        f"{onde}: precisa de {p.encontros} encontros, mas só há {p.viaveis} data(s) "
        f"viável(is) no ciclo (feriados/afastamentos/recesso) — NENHUM grupo gerado. "
        f"Reduza o nº de encontros, ofereça outro dia ou estenda o ciclo."
    )


def diagnosticar(local: Local, ciclo: Ciclo, ctx: ContextoCalendario, causa: str,
                 familia: list[Local] | None = None) -> LocalSemGrupo:
    """Monta o diagnóstico de um slot (ou grupo intensivo inteiro) que não fechou grupo."""
    dias = familia or [local]
    ocorrencias = sum(len(ocorrencias_dia(m.dia_semana, ciclo.data_inicio, ciclo.data_fim))
                      for m in dias)
    viaveis = 0 if causa == "sem_docente" else len(
        {d for m in dias for d in ctx.datas_viaveis(m, ciclo)})
    return LocalSemGrupo(
        local_id=local.id, area_id=local.area_id, campo=local.campo, unidade=local.unidade,
        dia=rotulo(local.dia_semana), turno=rotulo(local.turno),
        hora_inicio=local.hora_inicio, hora_fim=local.hora_fim,
        encontros=local.numero_encontros, ocorrencias=ocorrencias, viaveis=viaveis,
        horas_sessao=horas_sessao(local), passagem_grupo=bool(local.passagem_grupo),
        causa=causa,
        quando=" + ".join(f"{rotulo(m.dia_semana)} {m.hora_inicio:%H:%M}–{m.hora_fim:%H:%M}"
                          for m in familia) if familia else "",
    )


def _nome_area(local: Local) -> str:
    """Nome da área do local para as mensagens (área — local)."""
    try:
        if local.area is not None:
            return local.area.nome
    except Exception:
        pass
    return f"área {local.area_id}"


def locais_ativos(db: Session, ciclo: Ciclo) -> list[Local]:
    return list(db.scalars(select(Local).where(
        Local.ciclo_id == ciclo.id, Local.ativo.is_(True)
    ).order_by(Local.id)).all())


def unidades(locais: list[Local]) -> list[tuple[Local, list[Local]]]:
    """Agrupa os locais em UNIDADES de molde: (local, família)."""
    por_ancora: dict[int, list[Local]] = {}
    for l in locais:
        if l.intensivo_ancora_id is not None:
            por_ancora.setdefault(l.intensivo_ancora_id, []).append(l)
    out: list[tuple[Local, list[Local]]] = []
    for l in locais:
        fam = por_ancora.get(l.intensivo_ancora_id) if l.intensivo_ancora_id else None
        if not fam or len(fam) < 2 or not any(m.id == l.intensivo_ancora_id for m in fam):
            out.append((l, []))
        elif l.id == l.intensivo_ancora_id:
            out.append((l, sorted(fam, key=lambda m: (IDX_DIA[m.dia_semana], m.id))))
    return out


def familia_de(local: Local, locais: list[Local]) -> list[Local]:
    """A família intensiva do local dentro de `locais` (âncora ou membro), ou []."""
    for ancora, fam in unidades(locais):
        if fam and any(m.id == local.id for m in fam):
            return fam
    return []


def caixas_do_local(local: Local, ciclo: Ciclo, ctx: ContextoCalendario,
                    familia: list[Local] | None = None) -> list[Caixa]:
    """Fatia as datas viáveis do slot em blocos de N; blocos completos viram caixas."""
    n = local.numero_encontros
    if n <= 0:
        return []
    familia = list(familia or [])
    if len(familia) >= 2:
        datas = sorted({d for m in familia for d in ctx.datas_viaveis(m, ciclo)})
        horas = sum(horas_sessao(m) for m in familia)
    else:
        familia = []
        datas = ctx.datas_viaveis(local, ciclo)
        horas = horas_sessao(local)
    passo = n - 1 if (local.passagem_grupo and n > 1) else n
    caixas: list[Caixa] = []
    onda = 0
    for i in range(0, len(datas), passo):
        bloco = datas[i:i + n]
        if len(bloco) < n:
            break
        onda += 1
        caixas.append(Caixa(
            local=local, area_id=local.area_id, onda=onda,
            datas=bloco, data_inicio=bloco[0], data_fim=bloco[-1],
            capacidade=local.capacidade, horas=horas, familia=tuple(familia),
        ))
    return caixas


def materializar_molde(
    db: Session,
    ciclo: Ciclo,
    ctx: ContextoCalendario,
    locais: list[Local] | None = None,
    avisos: list[str] | None = None,
    perdidos: list[LocalSemGrupo] | None = None,
) -> list[Caixa]:
    """Molde do ciclo: todas as caixas de todos os slots ativos. Determinístico (§4)."""
    if locais is None:
        locais = locais_ativos(db, ciclo)
    caixas: list[Caixa] = []
    for local, familia in unidades(locais):
        causa: str | None = None
        caixas_local: list[Caixa] = []
        com_docente = [m for m in (familia or [local]) if m.docente_id is not None]
        if not com_docente:
            causa = "sem_docente"
        else:
            caixas_local = caixas_do_local(local, ciclo, ctx, familia)
            if not caixas_local:
                causa = ("encontros_invalidos" if local.numero_encontros <= 0
                         else "datas_insuficientes")

        if causa is not None and (avisos is not None or perdidos is not None):
            diag = diagnosticar(local, ciclo, ctx, causa, familia)
            if perdidos is not None:
                perdidos.append(diag)
            if avisos is not None:
                avisos.append(mensagem(diag, _nome_area(local)))

        caixas.extend(caixas_local)
    return caixas
