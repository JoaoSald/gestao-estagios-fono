"""Diagnóstico da OFERTA antes de gerar a escala."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from math import ceil
from time import monotonic

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.rotulos import rotulo
from app.models.aluno import Aluno, Matricula
from app.models.catalogo import Area
from app.models.ciclo import Ciclo
from app.models.enums import DiaSemana, StatusMatricula
from app.models.local import Local
from app.services import area as area_service
from app.services.motor import calendario, molde

ORDEM_DIA = list(calendario.IDX_DIA.keys())
DIAS_LETIVOS = (DiaSemana.segunda, DiaSemana.terca, DiaSemana.quarta,
                DiaSemana.quinta, DiaSemana.sexta)


@dataclass
class SlotValidado:
    """Veredito de um slot: fecha grupo? quantos? com que capacidade e que CH?"""
    local: Local
    area_nome: str
    area_cor: str | None
    area_carga_exigida: int
    ocorrencias: int
    viaveis: int
    ondas: int
    capacidade_efetiva: int
    ch_derivada: float
    ch_sugerida: float
    status: str
    causa: str | None = None
    motivos: list[str] = field(default_factory=list)
    familia: list[Local] = field(default_factory=list)

    @property
    def dias(self) -> list[Local]:
        """Os locais-dia que este veredito cobre (1 no slot comum, N no intensivo)."""
        return self.familia or [self.local]

    @property
    def quando(self) -> str:
        from app.services.local import quando
        return quando(self.local, self.familia)

    @property
    def bloqueadas(self) -> int:
        return max(0, self.ocorrencias - self.viaveis)

    @property
    def encontros(self) -> int:
        return self.local.numero_encontros

    @property
    def sugerido(self) -> int:
        """Maior nº de encontros que ainda fecha 1 grupo neste slot (= datas viáveis)."""
        return self.viaveis

    @property
    def pode_sugerir(self) -> bool:
        """O atalho "↧ usar N" só existe para o slot que NÃO fecha por falta de datas."""
        return self.causa == "datas_insuficientes" and self.viaveis > 0

    @property
    def ch_abaixo(self) -> float:
        """Quanto a CH do slot fica abaixo do exigido pela área (0 = em dia)."""
        return max(0.0, self.area_carga_exigida - self.ch_derivada)

    @property
    def ch_abaixo_sugerido(self) -> float:
        return max(0.0, self.area_carga_exigida - self.ch_sugerida)


def _validar_slot(local: Local, ciclo: Ciclo, ctx: calendario.ContextoCalendario,
                  area: Area | None, areas_map: dict[int, Area],
                  familia: list[Local] | None = None) -> SlotValidado:
    """Veredito de UMA unidade do molde: o slot comum ou o grupo intensivo inteiro (a família é um
    grupo só, então "fecha grupo?" é pergunta da família, não de cada dia).
    """
    dias = familia or [local]
    ocorrencias = sum(len(calendario.ocorrencias_dia(
        m.dia_semana, ciclo.data_inicio, ciclo.data_fim)) for m in dias)
    sem_docente = all(m.docente_id is None for m in dias)
    viaveis = 0 if sem_docente else len({d for m in dias for d in ctx.datas_viaveis(m, ciclo)})
    caixas = [] if sem_docente else molde.caixas_do_local(local, ciclo, ctx, familia)
    horas = sum(calendario.horas_sessao(m) for m in dias) / len(dias)
    carga_area = area.carga_exigida if area else 0

    sv = SlotValidado(
        local=local,
        area_nome=(area_service.nome_completo(area, areas_map) if area else "?"),
        area_cor=(area_service.cor_efetiva(area, areas_map) if area else None),
        area_carga_exigida=carga_area,
        ocorrencias=ocorrencias, viaveis=viaveis,
        ondas=len(caixas),
        capacidade_efetiva=len(caixas) * local.capacidade,
        ch_derivada=round(
            sum(calendario.horas_sessao(caixas[0].local_em(d)) for d in caixas[0].datas)
            if caixas and familia else local.numero_encontros * horas, 1),
        ch_sugerida=round(viaveis * horas, 1),
        status="ok",
        familia=list(familia or []),
    )

    if sem_docente:
        sv.status, sv.causa = "falha", "sem_docente"
        sv.motivos.append("Sem docente responsável — o slot é pulado pelo motor.")
    elif local.numero_encontros <= 0:
        sv.status, sv.causa = "falha", "encontros_invalidos"
        sv.motivos.append(f"Número de encontros inválido ({local.numero_encontros}).")
    elif not caixas:
        sv.status, sv.causa = "falha", "datas_insuficientes"
        sv.motivos.append(
            f"Precisa de {local.numero_encontros} encontros e só há {viaveis} data(s) "
            f"viável(is) no ciclo — nenhum grupo fecha."
        )
    if sv.status != "falha" and sv.ch_abaixo > 0:
        sv.status, sv.causa = "atencao", "ch_abaixo"
        sv.motivos.append(
            f"CH do slot ({sv.ch_derivada:g}h) abaixo da exigida pela área "
            f"({carga_area}h) — faltam {sv.ch_abaixo:g}h."
        )
    return sv


def validar_locais(db: Session, ciclo: Ciclo) -> dict:
    """Veredito de todos os slots ativos + contagem por status. Não persiste nada."""
    ctx = calendario.carregar_contexto(db, ciclo)
    areas_map = {a.id: a for a in db.scalars(select(Area)).all()}
    slots = [
        _validar_slot(l, ciclo, ctx, areas_map.get(l.area_id), areas_map, fam)
        for l, fam in molde.unidades(molde.locais_ativos(db, ciclo))
    ]
    slots.sort(key=lambda s: (s.area_nome, s.local.campo,
                              calendario.IDX_DIA[s.local.dia_semana], s.local.hora_inicio))
    problemas = sorted([s for s in slots if s.status != "ok"],
                       key=lambda s: (s.status != "falha", s.area_nome, s.local.campo))
    return {
        "slots": slots,
        "problemas": problemas,
        "n_falha": sum(1 for s in slots if s.status == "falha"),
        "n_atencao": sum(1 for s in slots if s.status == "atencao"),
        "n_ok": sum(1 for s in slots if s.status == "ok"),
        "vagas_totais": sum(s.capacidade_efetiva for s in slots),
    }


def _rotulo_faixa(ini: time, fim: time) -> str:
    return f"{ini.strftime('%H:%M')}–{fim.strftime('%H:%M')}"


def _hora_decimal(t: time) -> float:
    return t.hour + t.minute / 60.0


def linha_do_tempo(slots: list[SlotValidado]) -> dict:
    """T1b — cada dia como uma régua de horas, com um bloco colorido por estágio."""
    if not slots:
        return {"dias": [], "horas": [], "ini": 0, "fim": 0}
    por_dia = [(s, lo) for s in slots for lo in s.dias]
    ini = int(min(_hora_decimal(lo.hora_inicio) for _, lo in por_dia))
    fim = int(-(-max(_hora_decimal(lo.hora_fim) for _, lo in por_dia) // 1))
    span = max(1, fim - ini)

    dias = []
    for d in ORDEM_DIA:
        do_dia = sorted([(s, lo) for s, lo in por_dia if lo.dia_semana == d],
                        key=lambda t: (t[1].hora_inicio, t[1].hora_fim))
        if not do_dia:
            continue
        pistas: list[float] = []
        blocos = []
        for s, lo in do_dia:
            h0, h1 = _hora_decimal(lo.hora_inicio), _hora_decimal(lo.hora_fim)
            alvo = next((i for i, ate in enumerate(pistas) if ate <= h0), None)
            if alvo is None:
                pistas.append(h1)
                alvo = len(pistas) - 1
            else:
                pistas[alvo] = h1
            blocos.append({
                "slot": s, "pista": alvo,
                "esquerda": round((h0 - ini) / span * 100, 3),
                "largura": round((h1 - h0) / span * 100, 3),
                "faixa": _rotulo_faixa(lo.hora_inicio, lo.hora_fim),
            })
        dias.append({"dia": rotulo(d), "blocos": blocos, "pistas": len(pistas)})
    return {"dias": dias, "horas": list(range(ini, fim + 1)), "ini": ini, "fim": fim}


def capacidade_vs_demanda(db: Session, ciclo: Ciclo, slots: list[SlotValidado]) -> list[dict]:
    """T4 — por área: matrículas em andamento × vagas que a oferta realmente fecha."""
    areas_map = {a.id: a for a in db.scalars(select(Area)).all()}
    demanda: dict[int, int] = {}
    for area_id, n in db.execute(
        select(Matricula.area_id, func.count())
        .join(Aluno, Matricula.aluno_id == Aluno.id)
        .where(Aluno.ciclo_id == ciclo.id, Matricula.status == StatusMatricula.em_andamento)
        .group_by(Matricula.area_id)
    ).all():
        demanda[area_id] = n

    por_area: dict[int, dict] = {}
    for s in slots:
        r = por_area.setdefault(s.local.area_id, {
            "nome": s.area_nome, "cor": s.area_cor, "slots": 0, "sem_grupo": 0,
            "ondas": 0, "vagas": 0,
        })
        r["slots"] += 1
        r["ondas"] += s.ondas
        r["vagas"] += s.capacidade_efetiva
        if s.ondas == 0:
            r["sem_grupo"] += 1

    for area_id, n in demanda.items():
        if area_id not in por_area:
            ar = areas_map.get(area_id)
            por_area[area_id] = {
                "nome": (area_service.nome_completo(ar, areas_map) if ar else "?"),
                "cor": (area_service.cor_efetiva(ar, areas_map) if ar else None),
                "slots": 0, "sem_grupo": 0, "ondas": 0, "vagas": 0,
            }

    linhas = []
    for area_id, r in por_area.items():
        dem = demanda.get(area_id, 0)
        linhas.append({**r, "area_id": area_id, "demanda": dem,
                       "saldo": r["vagas"] - dem})
    linhas.sort(key=lambda r: (r["saldo"], r["nome"]))
    return linhas


def analise_oferta(db: Session, ciclo: Ciclo, com_demanda: bool = False,
                   validacao: dict | None = None) -> dict:
    """Pacote pronto para a tela: validador + régua de horários (+ demanda quando pedido)."""
    val = validacao or validar_locais(db, ciclo)
    ctx = {"validacao": val, "timeline": linha_do_tempo(val["slots"])}
    if com_demanda:
        ctx["demanda"] = capacidade_vs_demanda(db, ciclo, val["slots"])
    return ctx


@dataclass
class ViabilidadeAluno:
    aluno_id: int
    nome: str
    matriculadas: int
    fecham: int
    faltam: list[str] = field(default_factory=list)
    pico: float = 0.0

    @property
    def completo(self) -> bool:
        return self.fecham >= self.matriculadas


@dataclass(frozen=True)
class Hipotese:
    """Uma mudança na oferta a ser MEDIDA com o motor (uma rodada por hipótese)."""
    tipo: str
    area_id: int
    dia: object = None
    delta: int = 0

    @classmethod
    def normalizar(cls, h) -> "Hipotese":
        """Aceita `(area_id, dia)` — a forma antiga, ainda usada por `simular_oferta`."""
        return h if isinstance(h, cls) else cls("dia", h[0], dia=h[1])


@dataclass
class Destrava:
    """Mudança na oferta que faria alunos passarem a fechar o ciclo."""
    area_nome: str
    dia: str
    alunos: int
    area_id: int = 0
    dia_enum: object = None
    dias_atuais: list[str] = field(default_factory=list)
    carga: int = 0


def _maior_combinacao(areas, por_area, bloq) -> dict:
    """Maior conjunto de áreas que cabem juntas (busca com poda). Ignora capacidade."""
    from app.services.motor.restricoes import viola_restricoes
    cands = {a: sorted(por_area.get(a, []), key=lambda c: c.data_inicio) for a in areas}
    ordem = sorted(areas, key=lambda a: len(cands[a]))
    melhor: dict = {}

    def rec(i, atual, escolha) -> bool:
        nonlocal melhor
        if len(escolha) > len(melhor):
            melhor = dict(escolha)
            if len(melhor) == len(ordem):
                return True
        if i == len(ordem) or len(escolha) + (len(ordem) - i) <= len(melhor):
            return False
        a = ordem[i]
        for c in cands[a]:
            if viola_restricoes(atual, c, bloq) is None:
                escolha[a] = c
                if rec(i + 1, atual + [c], escolha):
                    return True
                del escolha[a]
        return rec(i + 1, atual, escolha)

    rec(0, [], {})
    return melhor


MAX_DESTRAVAS = 8
MAX_SIMULACOES = 3
MAX_CANDIDATOS = 40
MAX_DELTA_CAPACIDADE = 4
ORCAMENTO_CANDIDATOS = 40.0
ORCAMENTO_SUGESTOES = 60.0


def _dias_candidatos(por_area: dict[int, list]) -> list[object]:
    """Universo de hipóteses do "que dia abrir": seg–sex + qualquer dia já ofertado."""
    ja_usados = {lo.dia_semana for cxs in por_area.values() for cx in cxs for lo in cx.locais}
    return [d for d in ORDEM_DIA if d in DIAS_LETIVOS or d in ja_usados]


def _carga_por_dia(por_area: dict[int, list]) -> dict[object, int]:
    """Quantos grupos cada dia da semana já carrega — desempate dos candidatos: entre dias que
    rendem o mesmo, abrir no dia mais vazio espalha a grade em vez de amontoar tudo numa terça
    (e é justamente o amontoado que gera o conflito de 1h30).
    """
    carga: dict[object, int] = {}
    for cxs in por_area.values():
        for cx in cxs:
            for lo in cx.locais:
                carga[lo.dia_semana] = carga.get(lo.dia_semana, 0) + 1
    return carga


def _dias_da_area(caixas: list) -> list[str]:
    """Dias em que a área JÁ é ofertada, na ordem do calendário (rótulos pt-BR)."""
    dias = {lo.dia_semana for cx in caixas for lo in cx.locais}
    return [rotulo(d) for d in ORDEM_DIA if d in dias]


def _locais_da_area(caixas: list) -> list[dict]:
    """O que exatamente cadastrar: os locais (campo + turno + horário) que a área já tem."""
    vistos: dict[tuple, dict] = {}
    for cx in [c for c in caixas if not c.intensiva] or caixas:
        lo = cx.local
        vistos.setdefault((lo.campo, lo.turno, lo.hora_inicio, lo.hora_fim), {
            "campo": lo.campo,
            "turno": rotulo(lo.turno),
            "horario": f"{lo.hora_inicio:%H:%M}–{lo.hora_fim:%H:%M}",
            "encontros": lo.numero_encontros,
            "capacidade": lo.capacidade,
        })
    return list(vistos.values())


def _fila_agrupada(fila, nomes: dict[int, str]) -> dict:
    """Fila da simulação somada por CAUSA e por área."""
    por_tipo: dict[str, int] = {}
    por_area: dict[str, int] = {}
    for g in fila:
        por_tipo[g.tipo] = por_tipo.get(g.tipo, 0) + 1
        nome = nomes.get(g.area_id, "?")
        por_area[nome] = por_area.get(nome, 0) + 1
    return {
        "por_tipo": por_tipo,
        "por_area": sorted(por_area.items(), key=lambda kv: -kv[1]),
        "conflito": por_tipo.get("conflito", 0),
        "capacidade": por_tipo.get("capacidade", 0),
        "sem_grupo": por_tipo.get("sem_grupo", 0),
    }


def _rodizio(por_candidato: dict[int, list]) -> list:
    """Ordem de medição: a 1ª hipótese de CADA área primeiro, depois a 2ª de cada, etc."""
    candidatos: list = []
    for i in range(max((len(h) for h in por_candidato.values()), default=0)):
        candidatos.extend(hips[i] for hips in por_candidato.values() if i < len(hips))
    return candidatos


def sugerir_dias(sim: "Simulador", base: dict, por_area: dict[int, list]) -> dict:
    """"Que oferta abrir para os que sobraram?" — medido com o MOTOR, um candidato por vez."""
    nomes = sim.nomes
    na_fila: dict[int, int] = {}
    causa_area: dict[int, dict[str, int]] = {}
    for g in base["aguardando"]:
        na_fila[g.area_id] = na_fila.get(g.area_id, 0) + 1
        causa = causa_area.setdefault(g.area_id, {})
        causa[g.tipo] = causa.get(g.tipo, 0) + 1
    fila_areas = sorted(na_fila, key=lambda aid: -na_fila[aid])
    dias_uteis = _dias_candidatos(por_area)
    carga_dia = _carga_por_dia(por_area)

    por_candidato: dict[int, list[Hipotese]] = {}
    saturadas: list[dict] = []
    for aid in fila_areas:
        caixas_area = por_area.get(aid)
        if not caixas_area:
            continue
        dias_atuais = {lo.dia_semana for cx in caixas_area for lo in cx.locais}
        novos = sorted((d for d in dias_uteis if d not in dias_atuais),
                       key=lambda d: (carga_dia.get(d, 0), ORDEM_DIA.index(d)))
        if not novos:
            saturadas.append({"area_nome": nomes.get(aid, "?"),
                              "dias_atuais": _dias_da_area(caixas_area),
                              "na_fila": na_fila[aid]})
        hips = [Hipotese("dia", aid, dia=d) for d in novos]
        cap = Hipotese("capacidade", aid,
                       delta=min(MAX_DELTA_CAPACIDADE,
                                 max(1, ceil(na_fila[aid] / len(caixas_area)))))
        cheio = causa_area.get(aid, {}).get("capacidade", 0)
        conflito = causa_area.get(aid, {}).get("conflito", 0)
        por_candidato[aid] = [cap] + hips if (cheio >= conflito or not hips) else \
            hips[:1] + [cap] + hips[1:]
    candidatos = _rodizio(por_candidato)
    truncou = len(candidatos) > MAX_CANDIDATOS
    candidatos = candidatos[:MAX_CANDIDATOS]

    t0 = monotonic()
    avaliados = []
    for h in candidatos:
        if avaliados and monotonic() - t0 > ORCAMENTO_CANDIDATOS:
            truncou = True
            break
        r = sim.rodar([h])
        caixas_area = por_area[h.area_id]
        avaliados.append({
            "hip": h, "tipo": h.tipo, "area_id": h.area_id,
            "area_nome": nomes.get(h.area_id, "?"),
            "dia_enum": h.dia, "dia": rotulo(h.dia) if h.dia is not None else "",
            "dias_atuais": _dias_da_area(caixas_area),
            "locais": _locais_da_area(caixas_area),
            "delta": h.delta, "grupos": len(caixas_area),
            "capacidades": sorted({cx.capacidade for cx in caixas_area}),
            "vagas_extra": h.delta * len(caixas_area),
            "completos": r["completos"], "total": r["total"], "fila": r["fila"],
            "ganho": r["completos"] - base["completos"],
            "libera": base["fila"] - r["fila"],
            "carga_dia": carga_dia.get(h.dia, 0) if h.dia is not None else 0,
            "res": _numeros(r),
            "areas_fila": {g.area_id for g in r["aguardando"]},
        })
    avaliados.sort(key=lambda s: (-s["ganho"], -s["libera"], s["carga_dia"],
                                  ORDEM_DIA.index(s["dia_enum"]) if s["dia_enum"] else 9,
                                  s["area_nome"]))
    uteis = [s for s in avaliados if s["ganho"] > 0 or s["libera"] > 0]

    escada = []
    acumulado: list[Hipotese] = []
    rotulos: list[str] = []
    pendentes = list(avaliados)
    fila_atual = {g.area_id for g in base["aguardando"]}
    while pendentes and len(acumulado) < MAX_SIMULACOES:
        if acumulado and monotonic() - t0 > ORCAMENTO_SUGESTOES:
            truncou = True
            break
        elegiveis = [p for p in pendentes if p["area_id"] in fila_atual]
        if not elegiveis:
            break
        if not acumulado:
            opcoes = [(s, s["res"], s["areas_fila"]) for s in elegiveis]
        else:
            opcoes = [(s, *_rodada(sim, acumulado + [s["hip"]])) for s in elegiveis]
        ultimo = escada[-1] if escada else base
        s, r, areas = max(opcoes, key=lambda o: (o[1]["completos"], -o[1]["fila"],
                                                 na_fila.get(o[0]["area_id"], 0),
                                                 -o[0]["carga_dia"]))
        if (r["completos"] <= ultimo["completos"] and r["fila"] >= ultimo["fila"]
                and len(acumulado) >= MAX_SIMULACOES - 1):
            break
        acumulado.append(s["hip"])
        rotulos.append(_rotulo_hipotese(s))
        fila_atual = areas
        escada.append({
            "mudancas": list(rotulos), "n": len(acumulado),
            "ganho": r["completos"] - base["completos"],
            "libera": base["fila"] - r["fila"],
            **_numeros(r),
        })
        pendentes = [p for p in pendentes
                     if not (p["area_id"] == s["area_id"] and p["tipo"] == s["tipo"])]
        if r["completos"] == r["total"]:
            break
    if escada and escada[-1]["ganho"] <= 0 and escada[-1]["libera"] <= 0:
        escada = []
    return {
        "sugestoes": uteis,
        "sugestoes_agrupadas": _agrupar_sugestoes(uteis),
        "descartadas": [s for s in avaliados if s["ganho"] <= 0 and s["libera"] <= 0],
        "escada": escada,
        "base_hoje": _numeros(base),
        "areas_saturadas": saturadas,
        "avaliados": len(avaliados),
        "rodadas": sim.rodadas,
        "truncou": truncou,
    }


def _agrupar_sugestoes(uteis: list[dict]) -> list[dict]:
    """Uma linha por ÁREA, com os outros dias como ALTERNATIVAS medidas."""
    grupos: dict[tuple, dict] = {}
    for s in uteis:
        chave = (s["area_nome"], s["tipo"])
        g = grupos.get(chave)
        if g is None:
            grupos[chave] = {**s, "alternativas": []}
        else:
            g["alternativas"].append({"dia": s["dia"], "libera": s["libera"],
                                      "ganho": s["ganho"]})
    return list(grupos.values())


def _rodada(sim: "Simulador", hips: list) -> tuple[dict, set]:
    """Uma rodada da escada: os números + as áreas que continuam na fila (para a poda)."""
    r = sim.rodar(hips)
    return r, {g.area_id for g in r["aguardando"]}


def _rotulo_hipotese(s: dict) -> str:
    """A mudança em uma frase — é o que a escada lista como passo do plano."""
    if s["tipo"] == "capacidade":
        alunos = "aluno" if s["delta"] == 1 else "alunos"
        grupos = "grupo" if s["grupos"] == 1 else "grupos"
        return (f"+{s['delta']} {alunos} por grupo em {s['area_nome']} "
                f"({s['grupos']} {grupos})")
    return f"{s['area_nome']} também na {s['dia']}"


def _numeros(r: dict) -> dict:
    """Só os escalares da simulação — a escada da tela não precisa da fila detalhada."""
    return {k: v for k, v in r.items() if k not in ("aguardando", "fila_agrupada")}


def _agrupar_destravas(destravas: list[Destrava], locais_por_area: dict[int, list]) -> list[dict]:
    """Uma linha por ÁREA, com os dias como ALTERNATIVAS — não como lista de tarefas."""
    grupos: dict[str, dict] = {}
    for d in destravas:
        g = grupos.setdefault(d.area_nome, {
            "area_nome": d.area_nome, "dias_atuais": d.dias_atuais,
            "alunos": 0, "dia": d.dia, "_outros": [],
            "locais": _locais_da_area(locais_por_area.get(d.area_id, [])),
        })
        g["alunos"] = max(g["alunos"], d.alunos)
        if d.dia != g["dia"]:
            g["_outros"].append(d)
    for g in grupos.values():
        g["alternativas"] = [d.dia for d in sorted(g.pop("_outros"),
                                                   key=lambda d: ORDEM_DIA.index(d.dia_enum))]
    return sorted(grupos.values(), key=lambda g: (-g["alunos"], g["area_nome"]))


def fecha_o_ciclo(db: Session, ciclo: Ciclo) -> dict:
    """Quantos alunos conseguem fazer TODAS as suas áreas — e o que destravaria os demais."""
    import copy

    from app.models.aluno import RestricaoAlunoLocal
    from app.services.motor.restricoes import ch_pico

    ctx = calendario.carregar_contexto(db, ciclo)
    por_area: dict[int, list] = {}
    for cx in molde.materializar_molde(db, ciclo, ctx):
        por_area.setdefault(cx.area_id, []).append(cx)
    areas_map = {a.id: a for a in db.scalars(select(Area)).all()}
    nomes = {i: area_service.nome_completo(a, areas_map) for i, a in areas_map.items()}

    mats: dict[int, list[int]] = {}
    for m in db.scalars(select(Matricula).join(Aluno, Matricula.aluno_id == Aluno.id).where(
        Aluno.ciclo_id == ciclo.id, Matricula.status == StatusMatricula.em_andamento
    )).all():
        mats.setdefault(m.aluno_id, []).append(m.area_id)
    bloqs: dict[int, set[int]] = {}
    for r in db.scalars(select(RestricaoAlunoLocal).join(
        Aluno, RestricaoAlunoLocal.aluno_id == Aluno.id
    ).where(Aluno.ciclo_id == ciclo.id)).all():
        bloqs.setdefault(r.aluno_id, set()).add(r.local_id)

    dias_uteis = _dias_candidatos(por_area)
    carga_dia = _carga_por_dia(por_area)

    cache_sol: dict[tuple, dict] = {}
    cache_destrava: dict[tuple, list[tuple[int, object]]] = {}

    linhas: list[ViabilidadeAluno] = []
    destravam: dict[tuple[int, object], int] = {}
    for al in db.scalars(select(Aluno).where(Aluno.ciclo_id == ciclo.id)
                         .order_by(Aluno.nome)).all():
        areas = mats.get(al.id, [])
        if not areas:
            continue
        bloq = bloqs.get(al.id, set())
        assinatura = (tuple(sorted(areas)), tuple(sorted(bloq)))
        if assinatura not in cache_sol:
            cache_sol[assinatura] = _maior_combinacao(areas, por_area, bloq)
        sol = cache_sol[assinatura]
        fora = [a for a in areas if a not in sol]
        linhas.append(ViabilidadeAluno(
            aluno_id=al.id, nome=al.nome, matriculadas=len(areas), fecham=len(sol),
            faltam=sorted(nomes.get(a, "?") for a in fora),
            pico=ch_pico(list(sol.values())),
        ))
        if not fora:
            continue
        if assinatura not in cache_destrava:
            achados: list[tuple[int, object]] = []
            for a in areas:
                if not por_area.get(a):
                    continue
                dias_atuais = {lo.dia_semana for cx in por_area[a] for lo in cx.locais}
                for dia in dias_uteis:
                    if dia in dias_atuais:
                        continue
                    hip = dict(por_area)
                    extra = []
                    for cx in [c for c in por_area[a] if not c.intensiva]:
                        falso = copy.copy(cx.local)
                        falso.dia_semana = dia
                        extra.append(molde.Caixa(
                            local=falso, area_id=cx.area_id, onda=cx.onda, datas=cx.datas,
                            data_inicio=cx.data_inicio, data_fim=cx.data_fim,
                            capacidade=cx.capacidade, horas=cx.horas))
                    hip[a] = por_area[a] + extra
                    if len(_maior_combinacao(areas, hip, bloq)) == len(areas):
                        achados.append((a, dia))
                        if len(achados) >= MAX_DESTRAVAS:
                            break
                if len(achados) >= MAX_DESTRAVAS:
                    break
            cache_destrava[assinatura] = achados
        for a, dia in cache_destrava[assinatura]:
            destravam[(a, dia)] = destravam.get((a, dia), 0) + 1

    vagas_ciclo = sum(cx.capacidade for cxs in por_area.values() for cx in cxs)
    demanda_total = sum(len(a) for a in mats.values())

    incompletos = [l for l in linhas if not l.completo]
    faltam_por_area: dict[str, int] = {}
    for l in incompletos:
        for nome in l.faltam:
            faltam_por_area[nome] = faltam_por_area.get(nome, 0) + 1
    destravas = sorted(
        (Destrava(area_nome=nomes.get(aid, "?"), dia=rotulo(dia), alunos=n,
                  area_id=aid, dia_enum=dia,
                  dias_atuais=_dias_da_area(por_area.get(aid, [])),
                  carga=carga_dia.get(dia, 0))
         for (aid, dia), n in destravam.items()),
        key=lambda x: (-x.alunos, x.area_nome, x.carga, ORDEM_DIA.index(x.dia_enum)),
    )

    sim = Simulador(db, ciclo, caixas=[cx for cxs in por_area.values() for cx in cxs])
    real = sim.rodar([])
    sug = (sugerir_dias(sim, real, por_area)
           if real["completos"] < real["total"] else
           {"sugestoes": [], "sugestoes_agrupadas": [], "descartadas": [], "escada": [],
            "base_hoje": _numeros(real), "areas_saturadas": [], "avaliados": 0,
            "rodadas": sim.rodadas, "truncou": False})
    return {
        "linhas": sorted(linhas, key=lambda l: (l.completo, l.nome)),
        "total": len(linhas),
        "vagas_ciclo": vagas_ciclo,
        "demanda_total": demanda_total,
        "saldo_ciclo": vagas_ciclo - demanda_total,
        "sustenta": (int(vagas_ciclo / (demanda_total / len(linhas)))
                     if linhas and demanda_total else 0),
        "completos": len(linhas) - len(incompletos),
        "incompletos": len(incompletos),
        "faltam_por_area": sorted(faltam_por_area.items(), key=lambda kv: -kv[1]),
        "destravas": destravas,
        "destravas_agrupadas": _agrupar_destravas(destravas, por_area),
        "real": real,
        "gargalo": _gargalo(len(incompletos), real),
        **sug,
    }


def _gargalo(incompletos_forma: int, real: dict) -> str:
    """Onde o ciclo trava, em uma palavra — é isso que escolhe o remédio na tela."""
    if real["completos"] >= real["total"]:
        return "nenhum"
    if incompletos_forma:
        return "forma"
    ag = real["fila_agrupada"]
    return "capacidade" if ag["capacidade"] >= ag["conflito"] else "conflito"


def _turma(db: Session, ciclo: Ciclo):
    """(alunos na ordem da fila, áreas por aluno, blocklist por aluno) — carregado 1×."""
    from app.models.aluno import RestricaoAlunoLocal
    alunos = list(db.scalars(select(Aluno).where(Aluno.ciclo_id == ciclo.id)
                             .order_by(Aluno.ordenamento)).all())
    mats: dict[int, list[int]] = {}
    for m in db.scalars(select(Matricula).join(Aluno, Matricula.aluno_id == Aluno.id).where(
        Aluno.ciclo_id == ciclo.id, Matricula.status == StatusMatricula.em_andamento
    )).all():
        mats.setdefault(m.aluno_id, []).append(m.area_id)
    bloqs: dict[int, set[int]] = {}
    for r in db.scalars(select(RestricaoAlunoLocal).join(
        Aluno, RestricaoAlunoLocal.aluno_id == Aluno.id
    ).where(Aluno.ciclo_id == ciclo.id)).all():
        bloqs.setdefault(r.aluno_id, set()).add(r.local_id)
    return alunos, mats, bloqs


class Simulador:
    """Roda o MOTOR sobre ofertas hipotéticas — de novo e de novo, sem repetir o preparo."""

    def __init__(self, db: Session, ciclo: Ciclo, turma=None, caixas=None):
        from app.services.motor import persistencia
        self.db, self.ciclo = db, ciclo
        self.alunos, self.mats, self.bloqs = turma or _turma(db, ciclo)
        self.pins = persistencia.capturar_pins(db, ciclo)
        if caixas is None:
            caixas = molde.materializar_molde(db, ciclo, calendario.carregar_contexto(db, ciclo))
        self.base = caixas
        areas_map = {a.id: a for a in db.scalars(select(Area)).all()}
        self.nomes = {i: area_service.nome_completo(a, areas_map) for i, a in areas_map.items()}
        self.rodadas = 0

    def rodar(self, extras: list) -> dict:
        """Roda o motor sobre a oferta atual + as `extras` (`Hipotese`, ver a classe)."""
        import copy
        from dataclasses import replace

        from app.services.motor import consolidacao, preenchimento

        hips = [Hipotese.normalizar(h) for h in extras]
        caixas = [replace(c, ocupantes=[], fixos=set()) for c in self.base]
        for h in [x for x in hips if x.tipo == "dia"]:
            area_id, dia = h.area_id, h.dia
            origem = [c for c in caixas if c.area_id == area_id and not c.intensiva
                      and c.local.dia_semana != dia]
            rep: dict[tuple, int] = {}
            for c in origem:
                rep.setdefault((c.local.campo, c.local.turno, c.local.hora_inicio,
                                c.local.hora_fim), c.local.id)
            manter = set(rep.values())
            for cx in [c for c in origem if c.local.id in manter]:
                falso = copy.copy(cx.local)
                falso.dia_semana = dia
                caixas.append(replace(cx, local=falso, ocupantes=[], fixos=set()))
        for h in [x for x in hips if x.tipo == "capacidade"]:
            for cx in [c for c in caixas if c.area_id == h.area_id]:
                cx.capacidade += h.delta

        comp: dict[int, list] = {}
        fila: list = []
        preenchimento.aplicar_pins(caixas, self.pins, self.bloqs, comp)
        preenchimento.preencher(caixas, self.alunos, self.mats, self.bloqs, comp, fila)
        consolidacao.consolidar(caixas, self.bloqs, comp)
        self.rodadas += 1

        com_mat = [a for a in self.alunos if self.mats.get(a.id)]
        completos = sum(1 for a in com_mat
                        if len({cx.area_id for cx in comp.get(a.id, [])}) == len(self.mats[a.id]))
        return {
            "completos": completos,
            "total": len(com_mat),
            "alocados": sum(len(c.ocupantes) for c in caixas),
            "fila": len(fila),
            "vagas": sum(c.capacidade for c in caixas),
            "aguardando": fila,
            "fila_agrupada": _fila_agrupada(fila, self.nomes),
        }


def simular_oferta(db: Session, ciclo: Ciclo, extras: list[tuple[int, object]],
                   turma=None) -> dict:
    """"Se eu abrir estes dias, quantos alunos concluem o ciclo?" — uma rodada do motor."""
    return Simulador(db, ciclo, turma).rodar(extras)


def prever_geracao(db: Session, ciclo: Ciclo) -> dict:
    """O que a geração vai entregar, com a oferta como está — UMA rodada (~0,3s)."""
    return Simulador(db, ciclo).rodar([])


def medir_intensivo(db: Session, ciclo: Ciclo, local: Local) -> dict:
    """O que o local oferece COMO ESTÁ, para comparar antes × depois de ligar o intensivo."""
    from app.services.local import irmaos_de_campo
    ctx = calendario.carregar_contexto(db, ciclo)
    dias = [local, *irmaos_de_campo(db, local)]
    caixas = [cx for l, fam in molde.unidades(dias)
              for cx in molde.caixas_do_local(l, ciclo, ctx, fam)]
    out = {"grupos": len(caixas), "vagas": sum(c.capacidade for c in caixas)}
    tem_matricula = db.scalar(
        select(func.count()).select_from(Matricula).join(Aluno, Matricula.aluno_id == Aluno.id)
        .where(Aluno.ciclo_id == ciclo.id, Matricula.status == StatusMatricula.em_andamento)) or 0
    if tem_matricula:
        r = prever_geracao(db, ciclo)
        out.update(completos=r["completos"], total=r["total"])
    return out


def frase_efeito_intensivo(ligado: bool, antes: dict, depois: dict) -> str:
    """Toast do toggle: o efeito medido, em pt-BR, antes → depois."""
    partes = [f"Grupo intensivo {'ligado' if ligado else 'desligado'}.",
              f"Grupos deste local: {antes['grupos']} → {depois['grupos']} "
              f"({antes['vagas']} → {depois['vagas']} vagas no ciclo)."]
    if "completos" in antes and "completos" in depois:
        partes.append(f"Alunos que concluem o ciclo: {antes['completos']} → "
                      f"{depois['completos']} de {depois['total']}.")
        if depois["completos"] < antes["completos"]:
            partes.append("Piorou: os alunos passam a ocupar mais dias e mais horas na semana.")
    return " ".join(partes)
