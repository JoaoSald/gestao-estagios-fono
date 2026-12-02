"""Grupo intensivo: um grupo só faz todos os dias da família na mesma semana."""
from __future__ import annotations

from datetime import time

import pytest

from app.core.errors import DomainError
from app.models.enums import DiaSemana, StatusCiclo, Turno
from app.schemas.local import LocalUpdate
from app.services import local as local_service
import tests.factories as f


def _rascunho(db):
    c = f.ciclo(db)
    c.status = StatusCiclo.rascunho
    db.flush()
    return c


def _dois_dias(db, ciclo, campo="Campo Intensivo", **kw):
    area = f.area(db, carga=32)
    seg = f.local(db, ciclo, area, dia=DiaSemana.segunda, campo=campo, numero_encontros=8, **kw)
    qua = f.local(db, ciclo, area, dia=DiaSemana.quarta, campo=campo, numero_encontros=8,
                  hora_inicio=time(13, 0), hora_fim=time(16, 0), turno=Turno.tarde,
                  horas_sessao=3.0, **kw)
    return seg, qua


def test_ligar_junta_os_dias_do_campo_com_ancora_no_primeiro_dia(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    local_service.alternar_intensivo(db_session, qua.id)
    assert seg.intensivo_ancora_id == seg.id and qua.intensivo_ancora_id == seg.id
    assert [m.id for m in local_service.familia(db_session, qua)] == [seg.id, qua.id]

    local_service.alternar_intensivo(db_session, seg.id)
    assert seg.intensivo_ancora_id is None and qua.intensivo_ancora_id is None


def test_ligar_exige_outro_dia(db_session):
    ciclo = _rascunho(db_session)
    so = f.local(db_session, ciclo, f.area(db_session), campo="Campo Sozinho")
    with pytest.raises(DomainError, match="pelo menos dois dias"):
        local_service.alternar_intensivo(db_session, so.id)


def test_ligar_exige_mesmo_numero_de_encontros_e_alunos(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    qua.numero_encontros = 10
    db_session.flush()
    with pytest.raises(DomainError, match="mesmo número de encontros"):
        local_service.alternar_intensivo(db_session, seg.id)
    assert seg.intensivo_ancora_id is None


def test_so_no_bootstrap(db_session):
    ciclo = f.ciclo(db_session)
    seg, _ = _dois_dias(db_session, ciclo)
    with pytest.raises(DomainError, match="preparação do ciclo"):
        local_service.alternar_intensivo(db_session, seg.id)


def test_editar_encontros_capacidade_e_passagem_propaga_para_a_familia(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    local_service.alternar_intensivo(db_session, seg.id)
    local_service.atualizar(db_session, seg.id, LocalUpdate(
        numero_encontros=12, capacidade=6, passagem_grupo=True))
    assert (qua.numero_encontros, qua.capacidade, qua.passagem_grupo) == (12, 6, True)
    assert qua.carga_horaria == 36


def test_mudar_dia_para_um_ja_usado_pela_familia_recusa(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    local_service.alternar_intensivo(db_session, seg.id)
    with pytest.raises(DomainError, match="já usa a segunda"):
        local_service.atualizar(db_session, qua.id, LocalUpdate(dia_semana=DiaSemana.segunda))


def test_trocar_de_campo_sai_da_familia_e_desfaz_se_sobrar_um(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    local_service.alternar_intensivo(db_session, seg.id)
    local_service.atualizar(db_session, seg.id, LocalUpdate(campo="Outro Campo"))
    assert seg.intensivo_ancora_id is None and qua.intensivo_ancora_id is None


def test_desativar_a_ancora_passa_a_ancora_adiante(db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    sex = f.local(db_session, ciclo, db_session.get(type(seg.area), seg.area_id),
                  dia=DiaSemana.sexta, campo=seg.campo, numero_encontros=8)
    local_service.alternar_intensivo(db_session, seg.id)
    local_service.desativar(db_session, seg.id)
    assert seg.intensivo_ancora_id is None
    assert qua.intensivo_ancora_id == qua.id and sex.intensivo_ancora_id == qua.id


def test_tabela_mostra_toggle_e_dias_da_familia(client, db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    pg = client.get("/ui/locais/linhas")
    assert f"/ui/locais/{seg.id}/intensivo" in pg.text

    r = client.post(f"/ui/locais/{seg.id}/intensivo")
    assert r.status_code == 200 and seg.intensivo_ancora_id == seg.id
    assert "Seg + Qua" in r.text


def test_toggle_recusado_vira_toast_sem_trocar_a_tabela(client, db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo)
    qua.capacidade = 9
    db_session.flush()
    r = client.post(f"/ui/locais/{seg.id}/intensivo")
    assert r.headers.get("HX-Reswap") == "none"
    assert "mesmo número" in r.headers.get("HX-Trigger", "").encode().decode("unicode_escape")


def test_fora_do_bootstrap_a_coluna_e_so_leitura(client, db_session):
    ciclo = f.ciclo(db_session)
    seg, _ = _dois_dias(db_session, ciclo)
    pg = client.get("/ui/locais")
    assert f"/ui/locais/{seg.id}/intensivo" not in pg.text


def test_cadastro_em_lote_ja_nasce_intensivo(client, db_session):
    _rascunho(db_session)
    area = f.area(db_session)
    form = client.get("/ui/locais/form")
    assert 'name="intensivo"' in form.text
    r = client.post("/ui/locais", data={
        "area_id": str(area.id), "campo": "Campo Lote Intensivo", "unidade": "",
        "capacidade": "4", "numero_encontros": "8", "docente_id": "", "preceptor": "",
        "intensivo": "on",
        "dia_semana": ["terca", "quinta"], "turno": ["manha", "tarde"],
        "hora_inicio": ["08:00", "13:00"], "hora_fim": ["12:00", "17:00"],
    })
    assert r.status_code == 200 and "HX-Retarget" not in r.headers, r.text[:300]
    criados = [l for l in local_service.listar(db_session) if l.campo == "Campo Lote Intensivo"]
    assert len(criados) == 2
    assert {l.intensivo_ancora_id for l in criados} == {min(l.id for l in criados)}


def test_form_de_edicao_avisa_que_e_familia(client, db_session):
    ciclo = _rascunho(db_session)
    seg, _ = _dois_dias(db_session, ciclo)
    local_service.alternar_intensivo(db_session, seg.id)
    r = client.get(f"/ui/locais/{seg.id}/form")
    assert "grupo intensivo" in r.text and "Segunda + Quarta" in r.text


def test_clone_de_ciclo_refaz_a_familia_nas_copias(db_session):
    from datetime import date, datetime
    from sqlalchemy import select
    from app.models.ciclo import Ciclo
    from app.models.local import Local
    from app.services.ciclo import _clonar_locais
    velho = Ciclo(data_inicio=date(2030, 3, 1), data_fim=date(2030, 12, 1),
                  status=StatusCiclo.encerrado, encerrado_em=datetime(2099, 1, 1))
    novo = Ciclo(data_inicio=date(2031, 3, 1), data_fim=date(2031, 12, 1),
                 status=StatusCiclo.rascunho)
    db_session.add_all([velho, novo])
    db_session.flush()
    seg, qua = _dois_dias(db_session, velho, campo="Campo Clone Intensivo")
    seg.intensivo_ancora_id = qua.intensivo_ancora_id = seg.id
    db_session.flush()

    _clonar_locais(db_session, novo)
    copias = db_session.scalars(select(Local).where(Local.ciclo_id == novo.id)
                                .order_by(Local.id)).all()
    assert len(copias) == 2
    assert {c.intensivo_ancora_id for c in copias} == {copias[0].id}


from datetime import date  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from app.models.local import Local  # noqa: E402
from app.services.motor import molde  # noqa: E402
from app.services.motor.calendario import ContextoCalendario, ocorrencias_dia  # noqa: E402
from app.services.motor.molde import Caixa  # noqa: E402
from app.services.motor.restricoes import ch_pico, conflitos  # noqa: E402

CICLO = SimpleNamespace(id=1, data_inicio=date(2026, 3, 2), data_fim=date(2026, 7, 31))


def _mk(id_, dia, hi=time(8, 0), hf=time(12, 0), horas=4.0, n=4, ancora=None, **kw) -> Local:
    base = dict(id=id_, ciclo_id=1, area_id=1, campo="Campo X", docente_id=1,
                dia_semana=dia, turno=Turno.manha, hora_inicio=hi, hora_fim=hf,
                capacidade=4, carga_horaria=int(n * horas), horas_sessao=horas,
                numero_encontros=n, ativo=True, passagem_grupo=False,
                intensivo_ancora_id=ancora)
    base.update(kw)
    return Local(**base)


def _familia_seg_qua(n=4):
    seg = _mk(1, DiaSemana.segunda, n=n, ancora=1)
    qua = _mk(2, DiaSemana.quarta, hi=time(13, 0), hf=time(16, 0), horas=3.0, n=n, ancora=1)
    return seg, qua


def test_unidades_junta_a_familia_na_ancora_e_nao_repete_o_membro():
    seg, qua = _familia_seg_qua()
    solto = _mk(3, DiaSemana.sexta)
    un = molde.unidades([seg, qua, solto])
    assert [(l.id, [m.id for m in fam]) for l, fam in un] == [(1, [1, 2]), (3, [])]
    assert molde.unidades([seg]) == [(seg, [])]


def test_molde_intensivo_alterna_os_dias_e_soma_as_horas():
    seg, qua = _familia_seg_qua(n=4)
    caixas = molde.caixas_do_local(seg, CICLO, ContextoCalendario(), [seg, qua])
    c = caixas[0]
    assert c.local is seg and c.intensiva and [l.id for l in c.locais] == [1, 2]
    assert [d.weekday() for d in c.datas] == [0, 2, 0, 2]
    assert c.horas == 7.0
    assert c.local_em(c.datas[1]) is qua
    assert (c.data_fim - c.data_inicio).days < 14


def test_molde_intensivo_aproveita_datas_que_sobravam_separado():
    """O ganho real: N que não divide as datas de cada dia."""
    seg, qua = _familia_seg_qua()
    ctx = ContextoCalendario()
    n_seg = len(ocorrencias_dia(DiaSemana.segunda, CICLO.data_inicio, CICLO.data_fim))
    n_qua = len(ocorrencias_dia(DiaSemana.quarta, CICLO.data_inicio, CICLO.data_fim))
    n = (n_seg + n_qua) // 3
    assert n_seg // n == 1 and n_qua // n == 1
    for l in (seg, qua):
        l.numero_encontros = n
    separado = (len(molde.caixas_do_local(_mk(1, DiaSemana.segunda, n=n), CICLO, ctx))
                + len(molde.caixas_do_local(_mk(2, DiaSemana.quarta, n=n), CICLO, ctx)))
    junto = len(molde.caixas_do_local(seg, CICLO, ctx, [seg, qua]))
    assert junto > separado


def test_molde_intensivo_respeita_o_bloqueio_de_cada_dia():
    seg, qua = _familia_seg_qua()
    ctx = ContextoCalendario()
    ctx.indisp_local[qua.id] = [(CICLO.data_inicio, date(2026, 3, 31))]
    c = molde.caixas_do_local(seg, CICLO, ctx, [seg, qua])[0]
    assert all(not (d.weekday() == 2 and d.month == 3) for d in c.datas)
    assert c.datas[0].weekday() == 0


def test_materializar_molde_nao_gera_grupo_avulso_para_o_membro():
    seg, qua = _familia_seg_qua()
    caixas = molde.materializar_molde(None, CICLO, ContextoCalendario(), locais=[seg, qua])
    assert caixas and all(c.local is seg and c.intensiva for c in caixas)


def _cx(locais, horas, ini=date(2026, 3, 2), fim=date(2026, 5, 1)):
    return Caixa(local=locais[0], area_id=locais[0].area_id, onda=1, datas=[],
                 data_inicio=ini, data_fim=fim, capacidade=4, horas=horas,
                 familia=tuple(locais) if len(locais) > 1 else ())


def test_restricao_olha_o_horario_de_cada_dia_da_familia():
    seg, qua = _familia_seg_qua()
    intensiva = _cx([seg, qua], 7.0)
    outra = _cx([_mk(9, DiaSemana.quarta, hi=time(14, 0), hf=time(17, 0), area_id=9)], 3.0)
    achados = conflitos([outra], intensiva, set())
    assert [a.tipo for a in achados] == ["sobreposicao"]
    assert "Quarta" in achados[0].motivo
    livre = _cx([_mk(8, DiaSemana.terca, area_id=8)], 4.0)
    assert conflitos([livre], intensiva, set()) == []


def test_restricao_vale_nos_dois_sentidos():
    seg, qua = _familia_seg_qua()
    intensiva = _cx([seg, qua], 7.0)
    nova = _cx([_mk(9, DiaSemana.segunda, hi=time(12, 30), hf=time(14, 0), area_id=9)], 1.5)
    assert [a.tipo for a in conflitos([intensiva], nova, set())] == ["intervalo"]


def test_blocklist_de_qualquer_dia_da_familia_barra():
    seg, qua = _familia_seg_qua()
    assert conflitos([], _cx([seg, qua], 7.0), {qua.id})[0].tipo == "blocklist"


def test_carga_semanal_conta_os_dois_dias():
    seg, qua = _familia_seg_qua()
    assert ch_pico([_cx([seg, qua], 7.0)]) == 7.0


def test_gerar_escala_grava_sessoes_com_o_horario_de_cada_dia(db_session):
    from sqlalchemy import select
    from app.models.escala import Alocacao, Grupo, Sessao
    from app.services.motor import escala
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo="Campo Gera Intensivo")
    local_service.alternar_intensivo(db_session, seg.id)
    al = f.aluno(db_session, ciclo)
    f.matricular(db_session, al, db_session.get(type(seg.area), seg.area_id))

    escala.gerar_escala(db_session, ciclo)

    grupos = db_session.scalars(select(Grupo).where(
        Grupo.local_id.in_([seg.id, qua.id]))).all()
    assert grupos and {g.local_id for g in grupos} == {seg.id}
    aloc = db_session.scalars(select(Alocacao).where(Alocacao.aluno_id == al.id)).one()
    assert aloc.local_id == seg.id
    sess = db_session.scalars(select(Sessao).where(Sessao.alocacao_id == aloc.id)
                              .order_by(Sessao.data)).all()
    assert len(sess) == 8
    assert {(s.data.weekday(), s.hora_inicio, float(s.horas)) for s in sess} == {
        (0, time(8, 0), 4.0), (2, time(13, 0), 3.0)}


def _gerado(db_session, campo):
    """Família seg (8h–12h) + qua (13h–16h) gerada com 1 aluno, ciclo já em andamento."""
    from app.services.motor import escala
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo=campo)
    local_service.alternar_intensivo(db_session, seg.id)
    al = f.aluno(db_session, ciclo)
    f.matricular(db_session, al, db_session.get(type(seg.area), seg.area_id))
    escala.gerar_escala(db_session, ciclo)
    ciclo.status = StatusCiclo.em_andamento
    db_session.flush()
    return ciclo, seg, qua, al


QUANDO = "Segunda 08:00–12:00 + Quarta 13:00–16:00"


def test_validador_trata_a_familia_como_um_grupo_so(db_session):
    from app.services import analise_grade
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo="Campo Validador Intensivo")
    local_service.alternar_intensivo(db_session, seg.id)
    val = analise_grade.validar_locais(db_session, ciclo)
    meus = [s for s in val["slots"] if s.local.campo == "Campo Validador Intensivo"]
    assert len(meus) == 1
    s = meus[0]
    assert s.quando == QUANDO and [d.id for d in s.dias] == [seg.id, qua.id]
    assert s.ch_derivada == 28.0
    tl = analise_grade.linha_do_tempo(meus)
    assert [(d["dia"], d["blocos"][0]["faixa"]) for d in tl["dias"]] == [
        ("Segunda", "08:00–12:00"), ("Quarta", "13:00–16:00")]


def test_telas_de_operacao_mostram_os_dois_dias(db_session):
    from app.routers.ui import estagios_dados as ed
    ciclo, seg, _, al = _gerado(db_session, "Campo Tela Intensivo")
    linha = next(r for r in ed.dados_por_aluno(db_session, ciclo)["linhas"]
                 if r["aluno_id"] == al.id)
    assert linha["areas"][0]["quando"] == QUANDO
    locs = [l for a in ed.dados_grupos(db_session, ciclo, "todas")["areas"] for l in a["locais"]]
    assert next(l for l in locs if l["local_id"] == seg.id)["quando"] == QUANDO
    assert ed.dados_por_campo(db_session, ciclo, seg.id)["quando"] == QUANDO


def test_pagina_de_estagios_renderiza_o_intensivo(client, db_session):
    _gerado(db_session, "Campo Pagina Intensivo")
    r = client.get("/ui/estagios/conteudo", params={"vista": "grupos", "area": "todas"})
    assert r.status_code == 200 and QUANDO in r.text and "intensivo" in r.text


def _sessoes_do(db_session, aluno_id):
    from sqlalchemy import select
    from app.models.enums import StatusAlocacao
    from app.models.escala import Alocacao, Sessao
    aloc = db_session.scalars(select(Alocacao).where(
        Alocacao.aluno_id == aluno_id, Alocacao.status == StatusAlocacao.ativa)).one()
    return db_session.scalars(select(Sessao).where(Sessao.alocacao_id == aloc.id)
                              .order_by(Sessao.data)).all()


def test_remanejo_nao_cria_grupo_avulso_para_o_dia_da_familia(db_session):
    from sqlalchemy import select
    from app.models.escala import Grupo
    from app.services.motor import eventos_ciclo
    ciclo, seg, qua, _ = _gerado(db_session, "Campo Remanejo Intensivo")
    resumo = eventos_ciclo._processar_pendencias(db_session, ciclo, hoje=date(2026, 3, 1))
    assert resumo.novas_caixas == 0
    assert not db_session.scalars(select(Grupo).where(Grupo.local_id == qua.id)).all()


def test_desativar_um_dia_no_meio_do_ciclo_refaz_as_datas_no_dia_que_sobrou(db_session):
    from app.services.motor import eventos_ciclo
    ciclo, seg, qua, al = _gerado(db_session, "Campo Desativa Intensivo")
    assert {s.data.weekday() for s in _sessoes_do(db_session, al.id)} == {0, 2}

    local_service.desativar(db_session, qua.id)
    assert seg.intensivo_ancora_id is None
    eventos_ciclo._processar_pendencias(db_session, ciclo, hoje=date(2026, 3, 1))

    sess = _sessoes_do(db_session, al.id)
    assert len(sess) == 8
    assert {(s.data.weekday(), s.hora_inicio, float(s.horas)) for s in sess} == {
        (0, time(8, 0), 4.0)}


def test_reflow_pelo_dia_da_familia_opera_na_ancora(db_session):
    from app.services.motor import eventos_ciclo
    _, seg, qua, _ = _gerado(db_session, "Campo Reflow Intensivo")
    assert eventos_ciclo._unidade(db_session, qua)[0] is seg
    r = eventos_ciclo.reflow_afastamento(db_session, qua.id)
    assert r["descartes"] == 0


def test_simulador_nao_clona_grupo_intensivo_para_dia_novo(db_session):
    from app.services import analise_grade
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo="Campo Simulador Intensivo")
    local_service.alternar_intensivo(db_session, seg.id)
    al = f.aluno(db_session, ciclo)
    f.matricular(db_session, al, db_session.get(type(seg.area), seg.area_id))
    sim = analise_grade.Simulador(db_session, ciclo)
    base = sim.rodar([])
    com_sexta = sim.rodar([analise_grade.Hipotese("dia", seg.area_id, dia=DiaSemana.sexta)])
    assert com_sexta["vagas"] == base["vagas"]


def _toast(r) -> dict:
    import json
    return json.loads(r.headers["HX-Trigger"])["toast"]


def test_toggle_mostra_grupos_e_vagas_antes_e_depois(client, db_session):
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo="Campo Efeito Intensivo")
    r = client.post(f"/ui/locais/{seg.id}/intensivo")
    t = _toast(r)
    assert t["msg"].startswith("Grupo intensivo ligado. Grupos deste local: ")
    assert "vagas no ciclo" in t["msg"]
    assert "concluem" not in t["msg"]


def test_toggle_com_alunos_mede_quem_conclui(client, db_session):
    from app.services import analise_grade
    ciclo = _rascunho(db_session)
    seg, qua = _dois_dias(db_session, ciclo, campo="Campo Efeito Alunos")
    al = f.aluno(db_session, ciclo)
    f.matricular(db_session, al, db_session.get(type(seg.area), seg.area_id))
    antes = analise_grade.medir_intensivo(db_session, ciclo, seg)
    assert {"grupos", "vagas", "completos", "total"} <= antes.keys()
    t = _toast(client.post(f"/ui/locais/{seg.id}/intensivo"))
    assert "Alunos que concluem o ciclo:" in t["msg"]


def test_frase_avisa_quando_piora():
    from app.services.analise_grade import frase_efeito_intensivo
    msg = frase_efeito_intensivo(True, {"grupos": 2, "vagas": 8, "completos": 7, "total": 10},
                                 {"grupos": 3, "vagas": 12, "completos": 5, "total": 10})
    assert "2 → 3" in msg and "7 → 5 de 10" in msg and "Piorou" in msg
