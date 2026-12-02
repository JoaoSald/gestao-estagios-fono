"""Regras de Áreas — catálogo permanente, com composta/sub-áreas (§3)."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflito, DomainError, NaoEncontrado
from app.models.catalogo import Area
from app.models.enums import StatusCiclo, StatusMatricula
from app.models.local import IndisponibilidadeLocal, Local
from app.models.aluno import Aluno, Matricula
from app.models.escala import Alocacao, Grupo, Sessao
from app.schemas.area import AreaCreate, AreaUpdate
from app.services import common


def listar(db: Session, incluir_inativas: bool = False) -> list[Area]:
    """Áreas da oferta (ativas). `incluir_inativas` = o catálogo inteiro."""
    q = select(Area).order_by(Area.nome)
    if not incluir_inativas:
        q = q.where(Area.ativa.is_(True))
    return list(db.scalars(q).all())


def listar_leaf(db: Session) -> list[Area]:
    """Áreas matriculáveis/alocáveis da oferta: ativas e não compostas."""
    return list(db.scalars(select(Area).where(
        Area.ativa.is_(True), Area.composta.is_(False)).order_by(Area.nome)).all())


def listar_fora_da_oferta(db: Session) -> list[Area]:
    """Áreas do catálogo removidas da oferta (candidatas a "trazer de volta")."""
    return list(db.scalars(select(Area).where(Area.ativa.is_(False)).order_by(Area.nome)).all())


def nome_completo(area: Area, areas_map: dict[int, Area]) -> str:
    """Rótulo "Mãe - Sub" para sub-áreas; simples/mãe = o próprio nome."""
    if area.area_mae_id and area.area_mae_id in areas_map:
        return f"{areas_map[area.area_mae_id].nome} - {area.nome}"
    return area.nome


def cor_efetiva(area: Area, areas_map: dict[int, Area]) -> str | None:
    """Cor do catálogo; sub-área sem cor própria herda a da mãe (padrão da UI)."""
    if area.cor:
        return area.cor
    mae = areas_map.get(area.area_mae_id) if area.area_mae_id else None
    return mae.cor if mae else None


def obter(db: Session, area_id: int) -> Area:
    return common.obter_ou_404(db, Area, area_id, "Área")


def _por_nome(db: Session, nome: str, ignora_id: int | None = None) -> Area | None:
    """Área do catálogo com o mesmo nome, ignorando maiúsculas e espaços nas pontas."""
    alvo = nome.strip().casefold()
    for a in db.scalars(select(Area)).all():
        if a.id != ignora_id and a.nome.strip().casefold() == alvo:
            return a
    return None


def _validar_nome_unico(db: Session, nome: str, ignora_id: int | None = None) -> None:
    existente = _por_nome(db, nome, ignora_id)
    if existente is not None:
        fora = "" if existente.ativa else " (fora deste ciclo; use \"Trazer de volta\")"
        raise Conflito(f"Já existe uma área com o nome '{existente.nome}'{fora}.")


def _resolver_mae(db: Session, area_mae_id: int | None) -> Area | None:
    if area_mae_id is None:
        return None
    mae = db.get(Area, area_mae_id)
    if mae is None:
        raise NaoEncontrado("Área-mãe não encontrada.")
    return mae


def _exigir_edicao_da_oferta(db: Session) -> None:
    """Mudar a OFERTA (remover área, mover sub-área) só no bootstrap ou sem ciclo vivo."""
    ciclo = common.get_ciclo_ativo(db)
    if ciclo is not None and ciclo.status != StatusCiclo.rascunho:
        raise DomainError(
            "Áreas só podem ser removidas ou reorganizadas na preparação do ciclo "
            "(bootstrap). Com o ciclo em andamento, desative os locais.")


def _tem_locais_no_ciclo(db: Session, area_id: int) -> bool:
    ciclo = common.get_ciclo_ativo(db)
    if ciclo is None:
        return False
    return db.scalars(select(Local.id).where(
        Local.ciclo_id == ciclo.id, Local.area_id == area_id)).first() is not None


def _validar_nova_mae(db: Session, area: Area | None, mae: Area) -> None:
    """A mãe precisa ser área de 1º nível, ofertada e sem locais próprios no ciclo (composta não é
    alocável: os locais dela ficariam órfãos, invisíveis ao motor).
    """
    if area is not None and mae.id == area.id:
        raise DomainError("Uma área não pode ser sub-área dela mesma.")
    if mae.area_mae_id is not None:
        raise DomainError(f"'{mae.nome}' já é sub-área; não pode ter sub-áreas.")
    if not mae.ativa:
        raise DomainError(f"A área '{mae.nome}' não está na oferta deste ciclo.")
    if not mae.composta and _tem_locais_no_ciclo(db, mae.id):
        raise DomainError(
            f"A área '{mae.nome}' tem locais cadastrados neste ciclo e não pode virar "
            "composta. Remova os locais dela antes de criar sub-áreas.")


def recalcular_mae(db: Session, mae_id: int | None) -> None:
    """Composta e CH da mãe são DERIVADAS das sub-áreas ofertadas (sem commit)."""
    if mae_id is None:
        return
    mae = db.get(Area, mae_id)
    if mae is None:
        return
    db.flush()
    subs = db.scalars(select(Area).where(
        Area.area_mae_id == mae_id, Area.ativa.is_(True))).all()
    mae.composta = bool(subs)
    if subs:
        mae.carga_exigida = sum(s.carga_exigida for s in subs)


def criar(db: Session, dados: AreaCreate) -> Area:
    mae = _resolver_mae(db, dados.area_mae_id)

    existente = _por_nome(db, dados.nome)
    if existente is not None and not existente.ativa:
        if mae is not None:
            _validar_nova_mae(db, existente, mae)
        existente.ativa = True
        existente.carga_exigida = dados.carga_exigida
        if mae is not None:
            existente.area_mae_id = mae.id
            existente.fase = mae.fase
        recalcular_mae(db, existente.area_mae_id)
        common.commit(db, f"Não foi possível trazer de volta a área '{dados.nome}'.")
        db.refresh(existente)
        return existente
    _validar_nome_unico(db, dados.nome)

    composta = dados.composta
    pre_requisito = dados.pre_requisito
    fase = dados.fase
    cor = dados.cor

    if mae is not None:
        if composta:
            raise DomainError("Uma sub-área não pode ser composta.")
        _validar_nova_mae(db, None, mae)
        pre_requisito = False
        fase = fase or mae.fase
        cor = cor or mae.cor

    if dados.pre_requisito and not mae:
        _garantir_unico_prerequisito(db)

    area = Area(
        nome=dados.nome,
        carga_exigida=dados.carga_exigida,
        fase=fase,
        cor=cor,
        pre_requisito=pre_requisito,
        composta=composta,
        area_mae_id=dados.area_mae_id,
    )
    db.add(area)
    recalcular_mae(db, dados.area_mae_id)
    common.commit(db, f"Não foi possível criar a área '{dados.nome}'.")
    db.refresh(area)
    return area


def _garantir_unico_prerequisito(db: Session, ignora_id: int | None = None) -> None:
    q = select(Area).where(Area.pre_requisito.is_(True))
    if ignora_id is not None:
        q = q.where(Area.id != ignora_id)
    existente = db.scalars(q).first()
    if existente is not None:
        raise Conflito(
            f"Já existe uma área pré-requisito ('{existente.nome}'). "
            "Só pode haver uma."
        )


def atualizar(db: Session, area_id: int, dados: AreaUpdate) -> Area:
    """Edita a área. Nome/cor/fase valem para o catálogo (o passado não muda: o histórico guarda o nome congelado)."""
    area = obter(db, area_id)
    campos = dados.model_dump(exclude_unset=True)

    if "nome" in campos:
        _validar_nome_unico(db, campos["nome"], ignora_id=area_id)
    if campos.get("pre_requisito"):
        _garantir_unico_prerequisito(db, ignora_id=area_id)
    if area.composta:
        campos.pop("carga_exigida", None)

    mae_antiga = area.area_mae_id
    if "area_mae_id" in campos and campos["area_mae_id"] != mae_antiga:
        _exigir_edicao_da_oferta(db)
        nova_id = campos["area_mae_id"]
        if nova_id is not None:
            if campos.get("composta", area.composta):
                raise DomainError("Uma área composta não pode virar sub-área de outra.")
            nova = _resolver_mae(db, nova_id)
            _validar_nova_mae(db, area, nova)
            campos["fase"] = nova.fase
            campos["pre_requisito"] = False
    else:
        campos.pop("area_mae_id", None)

    for campo, valor in campos.items():
        setattr(area, campo, valor)
    recalcular_mae(db, mae_antiga)
    if area.area_mae_id != mae_antiga:
        recalcular_mae(db, area.area_mae_id)
    elif area.area_mae_id is not None and "carga_exigida" in campos:
        recalcular_mae(db, area.area_mae_id)
    common.commit(db, "Não foi possível atualizar a área.")
    db.refresh(area)
    return area


@dataclass
class ImpactoRemocao:
    """O que some ao remover a área do ciclo — mostrado ANTES de confirmar."""
    area: Area
    sub_areas: list[str] = field(default_factory=list)
    locais: int = 0
    matriculas: int = 0
    grupos: int = 0

    @property
    def gera_de_novo(self) -> bool:
        return self.grupos > 0


def _alvos(db: Session, area: Area) -> list[Area]:
    """A área e, se for mãe, todas as sub-áreas dela (ofertadas ou não)."""
    subs = db.scalars(select(Area).where(Area.area_mae_id == area.id)).all()
    return [area, *subs]


def _locais_no_ciclo(db: Session, area_ids: list[int]) -> list[Local]:
    ciclo = common.get_ciclo_ativo(db)
    if ciclo is None:
        return []
    return list(db.scalars(select(Local).where(
        Local.ciclo_id == ciclo.id, Local.area_id.in_(area_ids))).all())


def _matriculas_em_andamento(db: Session, area_ids: list[int]) -> list[Matricula]:
    ciclo = common.get_ciclo_ativo(db)
    if ciclo is None:
        return []
    return list(db.scalars(select(Matricula).join(Aluno, Aluno.id == Matricula.aluno_id).where(
        Aluno.ciclo_id == ciclo.id, Matricula.area_id.in_(area_ids),
        Matricula.status == StatusMatricula.em_andamento)).all())


def impacto_remocao(db: Session, area_id: int) -> ImpactoRemocao:
    area = obter(db, area_id)
    alvos = _alvos(db, area)
    ids = [a.id for a in alvos]
    locais = _locais_no_ciclo(db, ids)
    lids = [l.id for l in locais]
    grupos = db.scalar(select(func.count()).select_from(Grupo).where(
        Grupo.local_id.in_(lids))) if lids else 0
    return ImpactoRemocao(
        area=area, sub_areas=sorted(a.nome for a in alvos[1:] if a.ativa),
        locais=len(locais), matriculas=len(_matriculas_em_andamento(db, ids)),
        grupos=grupos or 0)


def _apagar_locais(db: Session, locais: list[Local]) -> None:
    """Apaga os locais do ciclo vivo e o que pende deles (alocações/sessões, indisponibilidades)."""
    if not locais:
        return
    lids = [l.id for l in locais]
    aloc = select(Alocacao.id).where(Alocacao.local_id.in_(lids))
    db.execute(delete(Sessao).where(Sessao.alocacao_id.in_(aloc)))
    db.execute(delete(Alocacao).where(Alocacao.local_id.in_(lids)))
    db.execute(delete(IndisponibilidadeLocal).where(IndisponibilidadeLocal.local_id.in_(lids)))
    for l in locais:
        db.delete(l)
    db.flush()


def _cancelar_matriculas(db: Session, mats: list[Matricula]) -> None:
    """Matrícula EM ANDAMENTO numa área que saiu da oferta é cancelada (apagada, como a desmarcação no cadastro do aluno). Concluídas/incompletas/interrompidas ficam: são histórico e carry-forward."""
    if not mats:
        return
    mids = [m.id for m in mats]
    aloc = select(Alocacao.id).where(Alocacao.matricula_id.in_(mids))
    db.execute(delete(Sessao).where(Sessao.alocacao_id.in_(aloc)))
    db.execute(delete(Alocacao).where(Alocacao.matricula_id.in_(mids)))
    for m in mats:
        db.delete(m)
    db.flush()


def _referenciada(db: Session, area_id: int) -> bool:
    """A área aparece em algum ciclo (locais, grupos, matrículas) ou é mãe de alguém?"""
    for q in (select(Local.id).where(Local.area_id == area_id),
              select(Grupo.id).where(Grupo.area_id == area_id),
              select(Matricula.id).where(Matricula.area_id == area_id),
              select(Area.id).where(Area.area_mae_id == area_id)):
        if db.scalars(q).first() is not None:
            return True
    return False


def remover(db: Session, area_id: int) -> ImpactoRemocao:
    """Remove a área (e as sub-áreas, se for mãe) da oferta do ciclo."""
    _exigir_edicao_da_oferta(db)
    impacto = impacto_remocao(db, area_id)
    area = impacto.area
    alvos = _alvos(db, area)
    ids = [a.id for a in alvos]
    mae_id = area.area_mae_id

    _apagar_locais(db, _locais_no_ciclo(db, ids))
    _cancelar_matriculas(db, _matriculas_em_andamento(db, ids))

    for a in reversed(alvos):
        if _referenciada(db, a.id):
            a.ativa = False
        else:
            db.delete(a)
        db.flush()
    recalcular_mae(db, mae_id)
    common.commit(db, "Não foi possível remover a área.")
    return impacto


def trazer_de_volta(db: Session, area_id: int) -> Area:
    """Religa na oferta uma área do catálogo (e a mãe, se for sub-área de mãe fora da oferta)."""
    _exigir_edicao_da_oferta(db)
    area = obter(db, area_id)
    area.ativa = True
    if area.area_mae_id is not None:
        mae = db.get(Area, area.area_mae_id)
        if mae is not None and not mae.ativa:
            mae.ativa = True
    if area.composta or db.scalars(select(Area.id).where(Area.area_mae_id == area.id)).first():
        for s in db.scalars(select(Area).where(Area.area_mae_id == area.id)).all():
            s.ativa = True
        recalcular_mae(db, area.id)
    recalcular_mae(db, area.area_mae_id)
    common.commit(db, "Não foi possível trazer a área de volta.")
    db.refresh(area)
    return area
