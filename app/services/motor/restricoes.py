"""As restrições duras de carga (§3) + escassez (§6.4)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time, timedelta

from app.core.rotulos import rotulo
from app.services.motor.molde import Caixa

MAX_HORAS_SEMANAIS = 30.0
INTERVALO_MIN_HORAS = 1.5


@dataclass
class Conflito:
    """Uma restrição dura violada, com os CULPADOS nomeados (§5.3)."""
    tipo: str
    motivo: str
    caixas: list[Caixa] = field(default_factory=list)
    semana: date | None = None


def janelas_sobrepoem(ini_a, fim_a, ini_b, fim_b) -> bool:
    return not (fim_a < ini_b or ini_a > fim_b)


def _min(t: time) -> int:
    return t.hour * 60 + t.minute


def gap_horas(ai: time, af: time, bi: time, bf: time) -> float:
    """Horas de folga entre dois horários no mesmo dia. Negativo = sobreposição."""
    if _min(af) <= _min(bi):
        return (_min(bi) - _min(af)) / 60.0
    if _min(bf) <= _min(ai):
        return (_min(ai) - _min(bf)) / 60.0
    return -1.0


def segunda_da_semana(d: date) -> date:
    """Segunda-feira da semana ISO de `d` — a chave canônica de "semana" no sistema."""
    return d - timedelta(days=d.weekday())


def ch_por_semana(caixas: list[Caixa]) -> dict[date, float]:
    """CH do aluno em CADA semana do ciclo. Chave = segunda-feira (§3.1/§5.2)."""
    por: dict[date, float] = {}
    for c in caixas:
        semana = segunda_da_semana(c.data_inicio)
        ultima = segunda_da_semana(c.data_fim)
        while semana <= ultima:
            por[semana] = round(por.get(semana, 0.0) + c.horas, 6)
            semana += timedelta(days=7)
    return por


def ch_pico(caixas: list[Caixa]) -> float:
    """Maior carga horária numa MESMA semana (§3.1/§5.2) — o que o teto de 30h limita."""
    return max(ch_por_semana(caixas).values(), default=0.0)


def conflitos(
    compromissos: list[Caixa],
    caixa: Caixa,
    bloqueados: set[int],
) -> list[Conflito]:
    """TODAS as restrições duras violadas ao colocar o aluno em `caixa`, com os culpados."""
    meus = caixa.locais
    if bloqueados and any(l.id in bloqueados for l in meus):
        return [Conflito("blocklist", "local bloqueado para este aluno")]

    culpados: dict[str, list[Caixa]] = {}
    dia_do: dict[str, object] = {}
    for c in compromissos:
        if not janelas_sobrepoem(c.data_inicio, c.data_fim, caixa.data_inicio, caixa.data_fim):
            continue
        pior: str | None = None
        for la in c.locais:
            for lb in meus:
                if la.dia_semana != lb.dia_semana:
                    continue
                gap = gap_horas(la.hora_inicio, la.hora_fim, lb.hora_inicio, lb.hora_fim)
                if gap < 0:
                    tipo = "sobreposicao"
                elif gap < INTERVALO_MIN_HORAS:
                    tipo = "intervalo"
                else:
                    continue
                dia_do.setdefault(tipo, lb.dia_semana)
                if pior != "sobreposicao":
                    pior = tipo
        if pior is not None:
            culpados.setdefault(pior, []).append(c)

    achados: list[Conflito] = []
    if culpados:
        frases = {
            "sobreposicao": "sobreposição de horário com outra área no mesmo dia "
                            f"({rotulo(dia_do.get('sobreposicao', meus[0].dia_semana))})",
            "intervalo": "faltam 1h30 entre áreas no mesmo dia "
                         f"({rotulo(dia_do.get('intervalo', meus[0].dia_semana))})",
        }
        achados = [Conflito(tipo, frases[tipo], caixas) for tipo, caixas in culpados.items()]

    ini_nova = segunda_da_semana(caixa.data_inicio)
    fim_nova = segunda_da_semana(caixa.data_fim)
    serie = ch_por_semana(compromissos)
    semana = ini_nova
    estourada: date | None = None
    while semana <= fim_nova:
        if serie.get(semana, 0.0) + caixa.horas > MAX_HORAS_SEMANAIS:
            estourada = semana
            break
        semana += timedelta(days=7)
    if estourada is not None:
        na_semana = [
            c for c in compromissos
            if segunda_da_semana(c.data_inicio) <= estourada <= segunda_da_semana(c.data_fim)
        ]
        achados.append(Conflito(
            "teto",
            f"passaria de {MAX_HORAS_SEMANAIS:g}h na semana de {estourada.strftime('%d/%m')}",
            na_semana, estourada,
        ))
    return achados


def viola_restricoes(
    compromissos: list[Caixa],
    caixa: Caixa,
    bloqueados: set[int],
) -> str | None:
    """Motivo (pt-BR) da 1ª restrição violada ao colocar o aluno em `caixa`, ou None."""
    achados = conflitos(compromissos, caixa, bloqueados)
    return achados[0].motivo if achados else None


def caixas_viaveis(
    caixas_da_area: list[Caixa],
    compromissos: list[Caixa],
    bloqueados: set[int],
) -> list[Caixa]:
    """Caixas da área COM vaga que passam nas 4 restrições dados os compromissos atuais."""
    return [
        c for c in caixas_da_area
        if c.tem_vaga() and viola_restricoes(compromissos, c, bloqueados) is None
    ]
