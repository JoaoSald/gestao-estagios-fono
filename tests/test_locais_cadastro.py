"""Cadastro de local: o mesmo local em vários dias da semana num envio só."""
from __future__ import annotations

from datetime import time

from sqlalchemy import select

from app.models.enums import DiaSemana, Turno
from app.models.local import Local
import tests.factories as f


def _form(area_id: int, campo: str, dias: list[tuple[str, str, str, str]], **extra) -> dict:
    """Payload do form do local; `dias` = [(dia, turno, início, fim), ...]."""
    return {
        "area_id": str(area_id), "campo": campo, "unidade": "Hospital Teste",
        "capacidade": "4", "numero_encontros": "6", "docente_id": "", "preceptor": "",
        "dia_semana": [d[0] for d in dias], "turno": [d[1] for d in dias],
        "hora_inicio": [d[2] for d in dias], "hora_fim": [d[3] for d in dias],
        **extra,
    }


def _locais(db, campo: str) -> list[Local]:
    return list(db.scalars(select(Local).where(Local.campo == campo).order_by(Local.id)).all())


def test_form_novo_permite_adicionar_dias(client, db_session):
    f.ciclo(db_session)
    r = client.get("/ui/locais/form")
    assert r.status_code == 200
    assert "data-add-dia" in r.text and "data-dia-modelo" in r.text
    assert 'name="dia_semana"' in r.text and 'name="hora_inicio"' in r.text


def test_form_de_edicao_tem_um_dia_so(client, db_session):
    ciclo = f.ciclo(db_session)
    local = f.local(db_session, ciclo, f.area(db_session))
    r = client.get(f"/ui/locais/{local.id}/form")
    assert r.status_code == 200
    assert "data-add-dia" not in r.text
    assert r.text.count('name="dia_semana"') == 1


def test_cria_um_local_por_dia_com_horarios_diferentes(client, db_session):
    f.ciclo(db_session)
    area = f.area(db_session)
    doc = f.docente(db_session)
    r = client.post("/ui/locais", data=_form(area.id, "Campo Multi", [
        ("segunda", "manha", "08:00", "12:00"),
        ("quarta", "tarde", "13:30", "16:30"),
        ("sexta", "manha", "09:00", "11:00"),
    ], docente_id=str(doc.id), passagem_grupo="on"))
    assert r.status_code == 200, r.text[:400]

    criados = _locais(db_session, "Campo Multi")
    assert [(l.dia_semana, l.turno) for l in criados] == [
        (DiaSemana.segunda, Turno.manha), (DiaSemana.quarta, Turno.tarde),
        (DiaSemana.sexta, Turno.manha)]
    assert [l.horas_sessao for l in criados] == [4.0, 3.0, 2.0]
    assert [l.carga_horaria for l in criados] == [24, 18, 12]
    assert [(l.hora_inicio, l.hora_fim) for l in criados][1] == (time(13, 30), time(16, 30))
    for l in criados:
        assert (l.area_id, l.unidade, l.docente_id, l.capacidade, l.numero_encontros,
                l.passagem_grupo, l.ativo) == (area.id, "Hospital Teste", doc.id, 4, 6, True, True)


def test_um_dia_so_continua_funcionando(client, db_session):
    f.ciclo(db_session)
    area = f.area(db_session)
    r = client.post("/ui/locais", data=_form(area.id, "Campo Unico",
                                             [("terca", "manha", "08:00", "12:00")]))
    assert r.status_code == 200
    assert len(_locais(db_session, "Campo Unico")) == 1


def test_dia_repetido_recusa_o_lote_inteiro_e_repreenche(client, db_session):
    f.ciclo(db_session)
    area = f.area(db_session)
    r = client.post("/ui/locais", data=_form(area.id, "Campo Repetido", [
        ("segunda", "manha", "08:00", "12:00"),
        ("quinta", "tarde", "13:00", "17:00"),
        ("segunda", "manha", "08:00", "11:00"),
    ]))
    assert r.headers.get("HX-Retarget") == "#modal-root"
    assert "repetido" in r.text
    assert _locais(db_session, "Campo Repetido") == []
    assert r.text.count('name="dia_semana"') == 3 + 1
    assert 'value="Campo Repetido"' in r.text and 'value="13:00"' in r.text


def test_horario_invalido_aponta_a_linha(client, db_session):
    f.ciclo(db_session)
    area = f.area(db_session)
    r = client.post("/ui/locais", data=_form(area.id, "Campo Hora Ruim", [
        ("segunda", "manha", "08:00", "12:00"),
        ("terca", "manha", "12:00", "08:00"),
    ]))
    assert "Dia 2" in r.text
    assert _locais(db_session, "Campo Hora Ruim") == []


def test_slot_ja_cadastrado_recusa_o_lote(client, db_session):
    ciclo = f.ciclo(db_session)
    area = f.area(db_session)
    existente = f.local(db_session, ciclo, area, dia=DiaSemana.quarta, campo="Campo Ja Existe")
    existente.unidade = "Hospital Teste"
    db_session.flush()
    r = client.post("/ui/locais", data=_form(area.id, "Campo Ja Existe", [
        ("segunda", "manha", "08:00", "12:00"),
        ("quarta", "manha", "08:00", "12:00"),
    ]))
    assert "já está cadastrado na quarta" in r.text
    assert [l.id for l in _locais(db_session, "Campo Ja Existe")] == [existente.id]


def test_slot_desativado_nao_bloqueia_novo_cadastro(client, db_session):
    ciclo = f.ciclo(db_session)
    area = f.area(db_session)
    velho = f.local(db_session, ciclo, area, dia=DiaSemana.quarta, campo="Campo Reaberto")
    velho.unidade, velho.ativo = "Hospital Teste", False
    db_session.flush()
    r = client.post("/ui/locais", data=_form(area.id, "Campo Reaberto",
                                             [("quarta", "manha", "08:00", "12:00")]))
    assert r.status_code == 200 and "HX-Retarget" not in r.headers
    assert len(_locais(db_session, "Campo Reaberto")) == 2


def test_api_json_recusa_slot_duplicado(client, db_session):
    corpo = {"area_id": 2, "campo": "Campo API Dup", "dia_semana": "quarta", "turno": "tarde",
             "hora_inicio": "13:00", "hora_fim": "17:00", "capacidade": 3,
             "carga_horaria": 40, "horas_sessao": 4}
    assert client.post("/locais", json=corpo).status_code == 201
    assert client.post("/locais", json=corpo).status_code == 409


def test_duplicar_abre_novo_local_preenchido_no_proximo_dia_livre(client, db_session):
    ciclo = f.ciclo(db_session)
    area = f.area(db_session)
    base = f.local(db_session, ciclo, area, dia=DiaSemana.terca, campo="Campo Duplicado",
                   hora_inicio=time(13, 0), hora_fim=time(17, 0), turno=Turno.tarde)
    f.local(db_session, ciclo, area, dia=DiaSemana.quarta, campo="Campo Duplicado",
            turno=Turno.tarde)

    pg = client.get("/ui/locais")
    assert f"/ui/locais/{base.id}/duplicar" in pg.text

    r = client.get(f"/ui/locais/{base.id}/duplicar")
    assert r.status_code == 200
    assert 'hx-post="/ui/locais"' in r.text
    assert 'value="Campo Duplicado"' in r.text and 'value="13:00"' in r.text
    linha = r.text.split("data-dias-lista", 1)[1].split("data-add-dia", 1)[0]
    assert '<option value="quinta" selected>' in linha


def _desativado(db, campo: str, dia: DiaSemana = DiaSemana.quinta) -> Local:
    ciclo = f.ciclo(db)
    l = f.local(db, ciclo, f.area(db), dia=dia, campo=campo)
    l.ativo = False
    db.flush()
    return l


def test_lista_mostra_so_ativos_e_oferece_os_desativados(client, db_session):
    ciclo = f.ciclo(db_session)
    ativo = f.local(db_session, ciclo, f.area(db_session), campo="Campo Visivel")
    morto = _desativado(db_session, "Campo No Lixo")

    pg = client.get("/ui/locais")
    assert "Campo Visivel" in pg.text and "Campo No Lixo" not in pg.text
    assert "Mostrar desativados (" in pg.text and "data-filtro-inativos" in pg.text

    r = client.get("/ui/locais/linhas", params={"inativos": "1"})
    assert "Campo No Lixo" in r.text and "Campo Visivel" in r.text
    assert f"/ui/locais/{morto.id}/reativar" in r.text
    assert "row-inativo" in r.text
    assert f"/ui/locais/{morto.id}/form" not in r.text
    assert f'hx-delete="/ui/locais/{morto.id}' not in r.text
    assert f"/ui/locais/{ativo.id}/form" in r.text

    r2 = client.get("/ui/locais/linhas", params={"q": "No Lixo"})
    assert "Campo No Lixo" not in r2.text


def test_desativar_some_da_lista_ou_fica_esmaecido_com_o_filtro(client, db_session):
    ciclo = f.ciclo(db_session)
    l = f.local(db_session, ciclo, f.area(db_session), campo="Campo Vai Pro Lixo")
    r = client.delete(f"/ui/locais/{l.id}")
    assert r.status_code == 200 and l.ativo is False
    assert "Campo Vai Pro Lixo" not in r.text

    l2 = f.local(db_session, ciclo, f.area(db_session), campo="Campo Lixo Filtrado")
    r2 = client.delete(f"/ui/locais/{l2.id}?inativos=1")
    assert "Campo Lixo Filtrado" in r2.text and "row-inativo" in r2.text


def test_reativar_volta_o_local_e_marca_pendencia_em_operacao(client, db_session):
    morto = _desativado(db_session, "Campo Reativado")
    ciclo = f.ciclo(db_session)
    ciclo.escala_desatualizada = False
    db_session.flush()

    r = client.post(f"/ui/locais/{morto.id}/reativar")
    assert r.status_code == 200
    assert morto.ativo is True
    assert ciclo.escala_desatualizada is True


def test_reativar_recusa_se_o_slot_ja_foi_recadastrado(db_session):
    import pytest
    from app.core.errors import Conflito
    from app.services import local as local_service
    morto = _desativado(db_session, "Campo Recadastrado")
    novo = f.local(db_session, f.ciclo(db_session), db_session.get(type(morto.area), morto.area_id),
                   dia=morto.dia_semana, campo="Campo Recadastrado")
    assert novo.ativo
    with pytest.raises(Conflito):
        local_service.reativar(db_session, morto.id)
    assert morto.ativo is False


def test_abrir_ciclo_nao_clona_locais_desativados(db_session):
    from datetime import date, datetime
    from app.models.ciclo import Ciclo
    from app.models.enums import StatusCiclo
    from app.services.ciclo import _clonar_locais
    velho = Ciclo(data_inicio=date(2030, 3, 1), data_fim=date(2030, 12, 1),
                  status=StatusCiclo.encerrado, encerrado_em=datetime(2099, 1, 1))
    novo = Ciclo(data_inicio=date(2031, 3, 1), data_fim=date(2031, 12, 1),
                 status=StatusCiclo.rascunho)
    db_session.add_all([velho, novo])
    db_session.flush()
    area = f.area(db_session)
    f.local(db_session, velho, area, campo="Clone Ativo")
    inativo = f.local(db_session, velho, area, campo="Clone Inativo")
    inativo.ativo = False
    db_session.flush()

    assert _clonar_locais(db_session, novo) == 1
    campos = db_session.scalars(select(Local.campo).where(Local.ciclo_id == novo.id)).all()
    assert campos == ["Clone Ativo"]
