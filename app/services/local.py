"""Regras de Locais/slot (§7 SLOT-DIA, §12, MOTOR §4)."""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflito, DomainError, NaoEncontrado
from app.core.rotulos import rotulo
from app.models.catalogo import Area, Docente, Preceptor
from app.models.local import Local
from app.schemas.local import LocalConfigCampo, LocalCreate, LocalUpdate
from app.services import common


def sugerir_numero_encontros(carga_horaria: int, horas_sessao: float) -> int:
    """Sugestão de N = ceil(carga_da_área / horas_por_sessão), mínimo 1 (MOTOR §4)."""
    return max(1, math.ceil(carga_horaria / horas_sessao))


def _validar_area_leaf(db: Session, area_id: int) -> Area:
    area = db.get(Area, area_id)
    if area is None:
        raise NaoEncontrado("Área não encontrada.")
    if not area.ativa:
        raise DomainError(f"A área '{area.nome}' não é ofertada neste ciclo.")
    if area.composta:
        raise DomainError(
            f"A área '{area.nome}' é composta (container) e não pode ter locais. "
            "Use uma sub-área."
        )
    return area


def listar(db: Session, incluir_inativos: bool = True) -> list[Local]:
    ciclo = common.exigir_ciclo_ativo(db)
    q = select(Local).where(Local.ciclo_id == ciclo.id).order_by(Local.campo)
    if not incluir_inativos:
        q = q.where(Local.ativo.is_(True))
    return list(db.scalars(q).all())


def obter(db: Session, local_id: int) -> Local:
    return common.obter_ou_404(db, Local, local_id, "Local")


def _validar_docente(db: Session, docente_id: int | None) -> None:
    if docente_id is not None and db.get(Docente, docente_id) is None:
        raise NaoEncontrado("Docente não encontrado.")


def _validar_preceptor(db: Session, tipo: str | None, preceptor_id: int | None) -> None:
    """Preceptor polimórfico: `tipo` diz em qual catálogo `preceptor_id` aponta."""
    if (tipo is None) != (preceptor_id is None):
        raise DomainError("Informe o preceptor e o seu tipo, ou deixe ambos em branco.")
    if tipo is None:
        return
    if tipo == "externo":
        if db.get(Preceptor, preceptor_id) is None:
            raise NaoEncontrado("Preceptor (externo) não encontrado.")
    elif tipo == "docente":
        if db.get(Docente, preceptor_id) is None:
            raise NaoEncontrado("Docente (como preceptor) não encontrado.")
    else:
        raise DomainError("Tipo de preceptor inválido.")


def _novo_local(ciclo_id: int, dados: LocalCreate) -> Local:
    return Local(
        ciclo_id=ciclo_id,
        area_id=dados.area_id,
        docente_id=dados.docente_id,
        preceptor_tipo=dados.preceptor_tipo,
        preceptor_id=dados.preceptor_id,
        unidade=dados.unidade,
        campo=dados.campo,
        dia_semana=dados.dia_semana,
        turno=dados.turno,
        hora_inicio=dados.hora_inicio,
        hora_fim=dados.hora_fim,
        capacidade=dados.capacidade,
        carga_horaria=dados.carga_horaria,
        horas_sessao=dados.horas_sessao,
        numero_encontros=(
            dados.numero_encontros
            if dados.numero_encontros is not None
            else sugerir_numero_encontros(dados.carga_horaria, dados.horas_sessao)
        ),
        passagem_grupo=dados.passagem_grupo,
        ativo=True,
    )


def _chave_slot(dados: LocalCreate | Local) -> tuple:
    """Identidade do slot (1 local = campo + dia + turno, na mesma área/unidade)."""
    return (dados.area_id, (dados.unidade or "").strip().lower(),
            dados.campo.strip().lower(), dados.dia_semana, dados.turno)


def _validar_slot_unico(db: Session, ciclo_id: int, dados: LocalCreate | Local) -> None:
    """Recusa cadastrar de novo um slot que já está ativo no ciclo (clique duplo, repetir o lote depois de um erro, etc.). Desativado não conta: aí o caminho é reativar."""
    existentes = db.scalars(select(Local).where(
        Local.ciclo_id == ciclo_id, Local.ativo.is_(True),
        Local.area_id == dados.area_id, Local.dia_semana == dados.dia_semana,
        Local.turno == dados.turno,
    )).all()
    chave = _chave_slot(dados)
    for l in existentes:
        if (l.area_id, (l.unidade or "").strip().lower(), l.campo.strip().lower(),
                l.dia_semana, l.turno) == chave:
            raise Conflito(
                f"O local '{dados.campo}' já está cadastrado na {rotulo(dados.dia_semana).lower()} "
                f"({rotulo(dados.turno).lower()}).")


def criar(db: Session, dados: LocalCreate) -> Local:
    return criar_varios(db, [dados])[0]


def criar_varios(db: Session, slots: list[LocalCreate], intensivo: bool = False) -> list[Local]:
    """Cria vários slots de uma vez (o mesmo local em vários dias da semana)."""
    if not slots:
        raise DomainError("Informe ao menos um dia da semana.")
    ciclo = common.exigir_ciclo_ativo(db)
    vistos: set[tuple] = set()
    for i, dados in enumerate(slots, start=1):
        prefixo = f"Dia {i}: " if len(slots) > 1 else ""
        _validar_area_leaf(db, dados.area_id)
        _validar_docente(db, dados.docente_id)
        _validar_preceptor(db, dados.preceptor_tipo, dados.preceptor_id)
        chave = _chave_slot(dados)
        if chave in vistos:
            raise DomainError(
                f"{prefixo}{rotulo(dados.dia_semana)} ({rotulo(dados.turno)}) está repetido. "
                "Cada dia e turno entra uma vez só.")
        vistos.add(chave)
        try:
            _validar_slot_unico(db, ciclo.id, dados)
        except Conflito as e:
            raise Conflito(prefixo + e.mensagem) from None
    locais = [_novo_local(ciclo.id, d) for d in slots]
    db.add_all(locais)
    if intensivo:
        _exigir_bootstrap(ciclo)
        db.flush()
        _formar_familia(locais)
    common.commit(db, "Não foi possível criar o local.")
    for l in locais:
        db.refresh(l)
    return locais


def atualizar(db: Session, local_id: int, dados: LocalUpdate) -> Local:
    local = obter(db, local_id)
    campos = dados.model_dump(exclude_unset=True)
    if "area_id" in campos:
        _validar_area_leaf(db, campos["area_id"])
    if "docente_id" in campos:
        _validar_docente(db, campos["docente_id"])

    antes = {k: getattr(local, k) for k in ("area_id", "unidade", "campo", "dia_semana")}
    for campo, valor in campos.items():
        setattr(local, campo, valor)
    if local.intensivo_ancora_id is not None:
        _ajustar_familia_na_edicao(db, local, antes)

    if local.hora_fim <= local.hora_inicio:
        raise DomainError("hora_fim deve ser maior que hora_inicio.")
    if {"preceptor_tipo", "preceptor_id"} & campos.keys():
        _validar_preceptor(db, local.preceptor_tipo, local.preceptor_id)
    if ("numero_encontros" not in campos
            and {"carga_horaria", "horas_sessao"} & campos.keys() and local.horas_sessao):
        local.numero_encontros = sugerir_numero_encontros(local.carga_horaria, local.horas_sessao)

    if {"docente_id", "preceptor_tipo", "preceptor_id"} & campos.keys():
        common.registrar_pendencia_infra(
            db, local.ciclo, f"Cobertura do local {local.campo} alterada.")
    else:
        common.registrar_atividade(db, local.ciclo, f"Local {local.campo} alterado.")
    common.commit(db, "Não foi possível atualizar o local.")
    db.refresh(local)
    return local


def configurar_campo(db: Session, local_id: int, dados: LocalConfigCampo) -> Local:
    """Atribui docente (obrigatório antes de gerar a escala, não no banco) e preceptor (polimórfico) ao slot."""
    local = obter(db, local_id)
    _validar_docente(db, dados.docente_id)
    _validar_preceptor(db, dados.preceptor_tipo, dados.preceptor_id)
    local.docente_id = dados.docente_id
    local.preceptor_tipo = dados.preceptor_tipo
    local.preceptor_id = dados.preceptor_id
    common.registrar_pendencia_infra(db, local.ciclo, f"Config. de campo do local {local.campo} alterada.")
    common.commit(db, "Não foi possível configurar o campo do local.")
    db.refresh(local)
    return local


def desativar(db: Session, local_id: int) -> Local:
    """Soft-delete: desativar em operação dispara remanejo (sessões futuras à fila)."""
    local = obter(db, local_id)
    if local.ativo:
        local.ativo = False
        if local.intensivo_ancora_id is not None:
            _sair_da_familia(db, local)
        common.registrar_pendencia_infra(
            db, local.ciclo, f"Local {local.campo} desativado — realocar estágios."
        )
    common.commit(db, "Não foi possível desativar o local.")
    db.refresh(local)
    return local


def reativar(db: Session, local_id: int) -> Local:
    """Desfaz o desativar. Em operação é OFERTA NOVA (§8.4)"""
    local = obter(db, local_id)
    if not local.ativo:
        _validar_slot_unico(db, local.ciclo_id, local)
        local.ativo = True
        common.registrar_pendencia_infra(
            db, local.ciclo, f"Local {local.campo} reativado."
        )
    common.commit(db, "Não foi possível reativar o local.")
    db.refresh(local)
    return local


def quando(local: Local, familia: list[Local] | None = None) -> str:
    """Dia e horário do grupo, como a tela mostra."""
    if familia:
        return " + ".join(f"{rotulo(m.dia_semana)} {m.hora_inicio:%H:%M}–{m.hora_fim:%H:%M}"
                          for m in familia)
    return (f"{rotulo(local.dia_semana)} · {rotulo(local.turno)} · "
            f"{local.hora_inicio:%H:%M}–{local.hora_fim:%H:%M}")


def mapa_familias(locais: list[Local]) -> dict[int, list[Local]]:
    """âncora_id → membros (por dia) das famílias intensivas presentes em `locais`."""
    from app.services.motor.molde import unidades
    return {l.id: fam for l, fam in unidades(locais) if fam}


def _exigir_bootstrap(ciclo) -> None:
    from app.models.enums import StatusCiclo
    if ciclo.status != StatusCiclo.rascunho:
        raise DomainError(
            "O grupo intensivo só pode ser ligado ou desligado na preparação do ciclo "
            "(bootstrap), antes da escala começar.")


def _mesmo_campo(a: Local, b: Local) -> bool:
    return (a.area_id == b.area_id and (a.unidade or "").strip().lower()
            == (b.unidade or "").strip().lower()
            and a.campo.strip().lower() == b.campo.strip().lower())


def familia(db: Session, local: Local) -> list[Local]:
    """Membros da família intensiva do local (ordenados por dia), ou [] se não tem."""
    if local.intensivo_ancora_id is None:
        return []
    from app.services.motor.calendario import IDX_DIA
    membros = db.scalars(select(Local).where(
        Local.intensivo_ancora_id == local.intensivo_ancora_id)).all()
    return sorted(membros, key=lambda l: (IDX_DIA[l.dia_semana], l.hora_inicio, l.id))


def irmaos_de_campo(db: Session, local: Local) -> list[Local]:
    """Outros dias ATIVOS do mesmo campo (mesma área/unidade/campo) no ciclo do local."""
    return [l for l in db.scalars(select(Local).where(
        Local.ciclo_id == local.ciclo_id, Local.ativo.is_(True),
        Local.area_id == local.area_id, Local.id != local.id)).all()
        if _mesmo_campo(l, local)]


def _validar_familia(membros: list[Local]) -> None:
    if len(membros) < 2:
        raise DomainError(
            "O grupo intensivo precisa de pelo menos dois dias do mesmo local. "
            "Adicione o outro dia (ou cadastre-o primeiro).")
    dias = [m.dia_semana for m in membros]
    if len(set(dias)) != len(dias):
        repetido = next(d for d in dias if dias.count(d) > 1)
        raise DomainError(
            f"O local tem mais de um horário na {rotulo(repetido).lower()}: o grupo "
            "intensivo usa um horário por dia. Desative o que sobra antes de ligar.")
    base = membros[0]
    for m in membros[1:]:
        if m.numero_encontros != base.numero_encontros or m.capacidade != base.capacidade:
            raise DomainError(
                "Para o grupo intensivo, todos os dias precisam ter o mesmo número de "
                "encontros e de alunos (é um grupo só). Hoje: "
                + ", ".join(f"{rotulo(x.dia_semana).lower()} {x.numero_encontros} enc./"
                            f"{x.capacidade} alunos" for x in membros) + ".")


def _formar_familia(membros: list[Local]) -> None:
    from app.services.motor.calendario import IDX_DIA
    _validar_familia(membros)
    ancora = min(membros, key=lambda l: (IDX_DIA[l.dia_semana], l.id))
    passagem = any(m.passagem_grupo for m in membros)
    for m in membros:
        m.intensivo_ancora_id = ancora.id
        m.passagem_grupo = passagem


def _sair_da_familia(db: Session, local: Local) -> None:
    """Tira o local da família; se sobrar 1 dia só, a família se desfaz."""
    from app.services.motor.calendario import IDX_DIA
    resto = [m for m in familia(db, local) if m.id != local.id]
    local.intensivo_ancora_id = None
    if len(resto) < 2:
        for m in resto:
            m.intensivo_ancora_id = None
        return
    nova = min(resto, key=lambda l: (IDX_DIA[l.dia_semana], l.id))
    for m in resto:
        m.intensivo_ancora_id = nova.id


def alternar_intensivo(db: Session, local_id: int) -> Local:
    """Liga (com todos os dias ativos do mesmo campo) ou desliga a família do local."""
    local = obter(db, local_id)
    _exigir_bootstrap(local.ciclo)
    if local.intensivo_ancora_id is not None:
        for m in familia(db, local):
            m.intensivo_ancora_id = None
        texto = f"Grupo intensivo desligado: {local.campo}."
    else:
        _formar_familia([local, *irmaos_de_campo(db, local)])
        texto = f"Grupo intensivo ligado: {local.campo}."
    common.registrar_atividade(db, local.ciclo, texto)
    common.commit(db, "Não foi possível alterar o grupo intensivo.")
    db.refresh(local)
    return local


def _ajustar_familia_na_edicao(db: Session, local: Local, antes: dict) -> None:
    """Mantém a família coerente quando um membro é editado."""
    mudou_local = any(getattr(local, k) != antes[k] for k in ("area_id", "unidade", "campo"))
    if mudou_local:
        _exigir_bootstrap(local.ciclo)
        _sair_da_familia(db, local)
        return
    outros = [m for m in familia(db, local) if m.id != local.id]
    if local.dia_semana != antes["dia_semana"] and any(
            m.dia_semana == local.dia_semana for m in outros):
        raise DomainError(
            f"Este local faz parte de um grupo intensivo que já usa a "
            f"{rotulo(local.dia_semana).lower()}. Escolha outro dia.")
    for m in outros:
        m.numero_encontros = local.numero_encontros
        if m.horas_sessao:
            m.carga_horaria = max(1, round(local.numero_encontros * m.horas_sessao))
        m.capacidade = local.capacidade
        m.passagem_grupo = local.passagem_grupo
