"""Oferta de áreas por ciclo: remover, redistribuir, trazer de volta, herdar no clone."""
from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.core.errors import DomainError
from app.models.aluno import Matricula
from app.models.catalogo import Area
from app.models.ciclo import Ciclo
from app.models.enums import StatusCiclo, StatusMatricula
from app.models.local import Local
from app.schemas.area import AreaCreate, AreaUpdate
from app.services import area as area_service
from app.services import matricula as matricula_service
from tests import factories as f


@pytest.fixture
def rascunho(db_session):
    cic = f.ciclo(db_session)
    cic.status = StatusCiclo.rascunho
    db_session.flush()
    return cic


def _composta(db, nome, subs: dict[str, int]):
    mae = area_service.criar(db, AreaCreate(nome=nome, carga_exigida=1, composta=False))
    filhas = {n: area_service.criar(db, AreaCreate(nome=n, carga_exigida=ch, area_mae_id=mae.id))
              for n, ch in subs.items()}
    return mae, filhas


def test_ch_da_mae_e_a_soma_das_subareas(db_session, rascunho):
    mae, subs = _composta(db_session, "Mãe Soma", {"Sub S1": 60, "Sub S2": 40})
    assert mae.composta and mae.carga_exigida == 100
    area_service.atualizar(db_session, subs["Sub S1"].id, AreaUpdate(carga_exigida=70))
    assert db_session.get(Area, mae.id).carga_exigida == 110
    area_service.atualizar(db_session, mae.id, AreaUpdate(carga_exigida=5))
    assert db_session.get(Area, mae.id).carga_exigida == 110


def test_remover_subarea_apaga_locais_e_cancela_matriculas(db_session, rascunho):
    mae, subs = _composta(db_session, "Mãe Remoção", {"Sub R1": 60, "Sub R2": 40})
    alvo = subs["Sub R1"]
    l1 = f.local(db_session, rascunho, alvo, campo="Campo R1a")
    f.local(db_session, rascunho, alvo, campo="Campo R1b", dia=f.DiaSemana.quarta)
    fica = f.local(db_session, rascunho, subs["Sub R2"], campo="Campo R2")
    al = f.aluno(db_session, rascunho)
    em_and = f.matricular(db_session, al, alvo)
    al2 = f.aluno(db_session, rascunho)
    concl = f.matricular(db_session, al2, alvo, status=StatusMatricula.concluida)

    imp = area_service.impacto_remocao(db_session, alvo.id)
    assert (imp.locais, imp.matriculas) == (2, 1)

    area_service.remover(db_session, alvo.id)
    assert db_session.get(Local, l1.id) is None
    assert db_session.get(Local, fica.id) is not None
    assert db_session.get(Matricula, em_and.id) is None
    assert db_session.get(Matricula, concl.id) is not None
    assert db_session.get(Area, alvo.id).ativa is False
    assert db_session.get(Area, mae.id).carga_exigida == 40
    assert alvo.id not in {a.id for a in area_service.listar_leaf(db_session)}


def test_remover_mae_leva_as_subareas(db_session, rascunho):
    mae, subs = _composta(db_session, "Mãe Inteira", {"Sub M1": 10, "Sub M2": 20})
    f.local(db_session, rascunho, subs["Sub M1"], campo="Campo M1")
    imp = area_service.remover(db_session, mae.id)
    assert imp.sub_areas == ["Sub M1", "Sub M2"] and imp.locais == 1
    for a in (mae, *subs.values()):
        assert db_session.get(Area, a.id) is None


def test_remover_nao_toca_ciclos_encerrados(db_session, rascunho):
    velho = Ciclo(data_inicio=date(2030, 3, 1), data_fim=date(2030, 12, 1),
                  status=StatusCiclo.encerrado, encerrado_em=datetime(2030, 12, 2))
    db_session.add(velho)
    db_session.flush()
    ar = f.area(db_session)
    antigo = f.local(db_session, velho, ar, campo="Do ano passado")
    f.local(db_session, rascunho, ar, campo="Deste ano")
    area_service.remover(db_session, ar.id)
    assert db_session.get(Local, antigo.id) is not None
    assert db_session.get(Area, ar.id).ativa is False


def test_remover_so_no_bootstrap(db_session):
    f.ciclo(db_session).status = StatusCiclo.em_andamento
    ar = f.area(db_session)
    with pytest.raises(DomainError, match="preparação do ciclo"):
        area_service.remover(db_session, ar.id)


def test_mover_subarea_para_outra_mae(db_session, rascunho):
    m1, s1 = _composta(db_session, "Mãe Origem", {"Sub Viajante": 30, "Sub Fica": 20})
    m2, _ = _composta(db_session, "Mãe Destino", {"Sub Dest": 10})
    area_service.atualizar(db_session, s1["Sub Viajante"].id, AreaUpdate(area_mae_id=m2.id))
    assert db_session.get(Area, m1.id).carga_exigida == 20
    assert db_session.get(Area, m2.id).carga_exigida == 40
    area_service.atualizar(db_session, s1["Sub Fica"].id, AreaUpdate(area_mae_id=None))
    assert db_session.get(Area, m1.id).composta is False
    assert db_session.get(Area, s1["Sub Fica"].id).area_mae_id is None


def test_area_com_locais_nao_vira_composta(db_session, rascunho):
    ar = f.area(db_session)
    f.local(db_session, rascunho, ar)
    with pytest.raises(DomainError, match="não pode virar composta"):
        area_service.criar(db_session, AreaCreate(nome="Sub Órfã", carga_exigida=10,
                                                  area_mae_id=ar.id))


def test_criar_com_nome_de_area_fora_da_oferta_traz_de_volta(db_session, rascunho):
    ar = f.area(db_session, nome="Área Que Volta", carga=40)
    al = f.aluno(db_session, rascunho)
    f.matricular(db_session, al, ar, status=StatusMatricula.concluida)
    area_service.remover(db_session, ar.id)
    assert db_session.get(Area, ar.id).ativa is False
    volta = area_service.criar(db_session, AreaCreate(nome="área que volta", carga_exigida=50))
    assert volta.id == ar.id and volta.ativa and volta.carga_exigida == 50


def test_matricula_em_andamento_recusa_area_fora_da_oferta(db_session, rascunho):
    ar = f.area(db_session)
    ar.ativa = False
    al = f.aluno(db_session, rascunho)
    db_session.flush()
    assert ar.id not in {a.id for a in matricula_service.areas_ofertadas(db_session, ar.fase)}
    from app.schemas.aluno import MatriculaItem
    with pytest.raises(DomainError, match="não é ofertada"):
        matricula_service.sincronizar(db_session, al, [MatriculaItem(area_id=ar.id)])


def test_clone_nao_herda_locais_de_area_fora_da_oferta(db_session):
    from app.services.ciclo import _clonar_locais
    velho = Ciclo(data_inicio=date(2030, 3, 1), data_fim=date(2030, 12, 1),
                  status=StatusCiclo.encerrado, encerrado_em=datetime(2099, 1, 1))
    novo = Ciclo(data_inicio=date(2031, 3, 1), data_fim=date(2031, 12, 1),
                 status=StatusCiclo.rascunho)
    db_session.add_all([velho, novo])
    db_session.flush()
    fica, sai = f.area(db_session), f.area(db_session)
    f.local(db_session, velho, fica, campo="Clone Fica")
    f.local(db_session, velho, sai, campo="Clone Sai")
    sai.ativa = False
    db_session.flush()
    assert _clonar_locais(db_session, novo) == 1
    assert db_session.scalars(select(Local.campo).where(Local.ciclo_id == novo.id)).all() == ["Clone Fica"]


def test_ui_confirmacao_mostra_impacto_e_remove(client, db_session, rascunho):
    ar = f.area(db_session, nome="Área Tela Remover")
    f.local(db_session, rascunho, ar)
    f.local(db_session, rascunho, ar, dia=f.DiaSemana.quinta)
    r = client.get(f"/ui/areas/{ar.id}/remover")
    assert r.status_code == 200
    assert "Área Tela Remover" in r.text and "<strong>2</strong> locais" in r.text
    r2 = client.delete(f"/ui/areas/{ar.id}/do-ciclo")
    assert r2.status_code == 200 and "recarregar-locais" in r2.headers["HX-Trigger"]
    assert db_session.scalars(select(Local).where(Local.area_id == ar.id)).all() == []
    assert db_session.get(Area, ar.id) is None


def test_ui_trazer_de_volta(client, db_session, rascunho):
    ar = f.area(db_session, nome="Área Tela Volta")
    ar.ativa = False
    db_session.flush()
    passo = client.get("/ui/bootstrap/passo3a")
    assert "Fora deste ciclo" in passo.text and "Área Tela Volta" in passo.text
    r = client.post(f"/ui/areas/{ar.id}/trazer-de-volta")
    assert r.status_code == 204
    assert db_session.get(Area, ar.id).ativa is True
