"""Fase 3 — Preenchimento automático do molde (§6)."""
from __future__ import annotations

from dataclasses import dataclass

from app.models.aluno import Aluno
from app.services.motor.molde import Caixa
from app.services.motor.restricoes import caixas_viaveis, viola_restricoes


@dataclass
class Aguardando:
    """Par (aluno, área) que não coube — fila do próximo ciclo, com o motivo (§6.5)."""
    aluno_id: int
    area_id: int
    motivo: str
    tipo: str = "conflito"


def indexar_por_area(caixas: list[Caixa]) -> dict[int, list[Caixa]]:
    idx: dict[int, list[Caixa]] = {}
    for c in caixas:
        idx.setdefault(c.area_id, []).append(c)
    return idx


def _escolher_caixa(
    viaveis: list[Caixa],
    comp: list[Caixa],
    bloq: set[int],
    pendentes: set[int],
    por_area: dict[int, list[Caixa]],
) -> Caixa:
    """Escolhe a caixa desta área subordinando o empacotamento à COBERTURA (§6.2)."""
    def preservadas(c: Caixa) -> int:
        comp_c = comp + [c]
        return sum(
            1 for a in pendentes
            if caixas_viaveis(por_area.get(a, []), comp_c, bloq)
        )

    return max(viaveis, key=lambda c: (preservadas(c), len(c.ocupantes), -c.data_inicio.toordinal()))


def classificar_sem_vaga(
    caixas_area: list[Caixa], comp: list[Caixa], bloqueados: set[int],
) -> tuple[str, str]:
    """(tipo, motivo) de por que esta área não coube para este aluno (§6.5)."""
    if not caixas_area:
        return "sem_grupo", "sem grupo para esta área no ciclo (refaz no próximo)"
    com_vaga = [c for c in caixas_area if c.tem_vaga()]
    if not com_vaga:
        return "capacidade", "todos os grupos da área estão cheios"
    for c in com_vaga:
        m = viola_restricoes(comp, c, bloqueados)
        if m:
            return "conflito", m
    return "conflito", "sem vaga viável"


def motivo_sem_vaga(caixas_area: list[Caixa], comp: list[Caixa], bloqueados: set[int]) -> str:
    """Só a frase pt-BR de `classificar_sem_vaga`."""
    return classificar_sem_vaga(caixas_area, comp, bloqueados)[1]


def _qualidade(escolha: dict[int, Caixa]) -> tuple[int, int]:
    """Objetivo lexicográfico do §6.2, como número: (COBERTURA, LOTAÇÃO)."""
    return (len(escolha), sum(len(c.ocupantes) for c in escolha.values()))


def _atribuir_guloso(
    pendentes: list[int],
    por_area: dict[int, list[Caixa]],
    comp: list[Caixa],
    bloq: set[int],
) -> dict[int, Caixa]:
    """A escolha histórica: most-constrained-first + `_escolher_caixa`, sem voltar atrás."""
    restantes = set(pendentes)
    escolha: dict[int, Caixa] = {}
    atual = list(comp)
    while restantes:
        area_id = min(restantes, key=lambda a: len(caixas_viaveis(por_area.get(a, []), atual, bloq)))
        restantes.discard(area_id)
        viaveis = caixas_viaveis(por_area.get(area_id, []), atual, bloq)
        if not viaveis:
            continue
        escolhida = _escolher_caixa(viaveis, atual, bloq, restantes, por_area)
        escolha[area_id] = escolhida
        atual.append(escolhida)
    return escolha


def _atribuir_busca(
    pendentes: list[int],
    por_area: dict[int, list[Caixa]],
    comp: list[Caixa],
    bloq: set[int],
    limite_nos: int = 40_000,
) -> dict[int, Caixa]:
    """Melhor atribuição do aluno por BUSCA COM PODA, em vez de escolha gulosa."""
    cands: dict[int, list[Caixa]] = {}
    for a in pendentes:
        cands[a] = sorted(
            (c for c in por_area.get(a, []) if c.tem_vaga()),
            key=lambda c: (-len(c.ocupantes), c.data_inicio.toordinal()),
        )
    ordem = sorted(pendentes, key=lambda a: len(cands[a]))

    melhor: dict[int, Caixa] = {}
    melhor_n = -1
    nos = 0
    total = len(ordem)

    def rec(i: int, atual: list[Caixa], escolha: dict[int, Caixa]) -> bool:
        """Devolve True quando pode parar (cobertura total atingida ou teto de nós)."""
        nonlocal melhor, melhor_n, nos
        nos += 1
        if nos > limite_nos:
            return True
        if len(escolha) > melhor_n:
            melhor_n, melhor = len(escolha), dict(escolha)
            if melhor_n == total:
                return True
        if i == total:
            return False
        if len(escolha) + (total - i) <= melhor_n:
            return False
        area_id = ordem[i]
        for c in cands[area_id]:
            if viola_restricoes(atual, c, bloq) is None:
                escolha[area_id] = c
                parar = rec(i + 1, atual + [c], escolha)
                del escolha[area_id]
                if parar:
                    return True
        return rec(i + 1, atual, escolha)

    rec(0, list(comp), {})
    return melhor


def preencher(
    caixas: list[Caixa],
    alunos_ordenados: list[Aluno],
    areas_por_aluno: dict[int, list[int]],
    bloqueados_por_aluno: dict[int, set[int]],
    compromissos: dict[int, list[Caixa]],
    aguardando: list[Aguardando],
) -> None:
    """Preenche as caixas in-place. `areas_por_aluno` = áreas `em_andamento` a alocar."""
    por_area = indexar_por_area(caixas)
    for aluno in alunos_ordenados:
        comp = compromissos.setdefault(aluno.id, [])
        bloq = bloqueados_por_aluno.get(aluno.id, set())
        feitas = {c.area_id for c in comp}
        pendentes = [a for a in areas_por_aluno.get(aluno.id, []) if a not in feitas]
        if not pendentes:
            continue

        guloso = _atribuir_guloso(pendentes, por_area, comp, bloq)
        if len(guloso) == len(pendentes):
            escolha = guloso
        else:
            busca = _atribuir_busca(pendentes, por_area, comp, bloq)
            escolha = busca if _qualidade(busca) > _qualidade(guloso) else guloso

        for area_id in sorted(pendentes):
            caixa = escolha.get(area_id)
            if caixa is None:
                continue
            caixa.ocupantes.append(aluno.id)
            comp.append(caixa)
        for area_id in sorted(pendentes):
            if area_id not in escolha:
                tipo, motivo = classificar_sem_vaga(por_area.get(area_id, []), comp, bloq)
                aguardando.append(Aguardando(aluno.id, area_id, motivo, tipo))


def aplicar_pins(
    caixas: list[Caixa],
    pins: list[tuple[int, int, int]],
    bloqueados_por_aluno: dict[int, set[int]],
    compromissos: dict[int, list[Caixa]],
) -> None:
    """Coloca antes os assentos preservados/pinados (§5) como compromissos FIXOS."""
    por_local: dict[int, list[Caixa]] = {}
    for c in caixas:
        por_local.setdefault(c.local.id, []).append(c)

    for aluno_id, local_id, onda in pins:
        comp = compromissos.setdefault(aluno_id, [])
        candidatos = por_local.get(local_id, [])
        if not candidatos:
            continue
        alvo = next((c for c in candidatos if c.onda == onda and c.tem_vaga()), None)
        if alvo is None:
            comvaga = [c for c in candidatos if c.tem_vaga()]
            comvaga.sort(key=lambda c: c.data_inicio)
            alvo = comvaga[0] if comvaga else None
        if alvo is None or aluno_id in alvo.ocupantes:
            continue
        alvo.ocupantes.append(aluno_id)
        alvo.fixos.add(aluno_id)
        comp.append(alvo)
