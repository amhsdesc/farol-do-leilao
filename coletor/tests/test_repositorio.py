"""Testes com banco real (PostgreSQL + PostGIS). Rodar com TEST_DATABASE_URL definido."""
from pathlib import Path

from coletor.cli import atualizar_busca
from coletor.coleta import executar

from .test_adaptadores import CAIXA, FONTE_SELETORES, mapa_leiloeiro

FIX = Path(__file__).parent / "fixtures"
FONTE_CAIXA = {"id": "caixa", "nome": "Caixa", "tipo": "csv_caixa", "uf": ["DF", "GO"], "detalhe": False}


def _csv_df(linhas_remover=(), trocar=None) -> bytes:
    texto = (FIX / "Lista_imoveis_DF.csv").read_bytes().decode("cp1252")
    linhas = [l for l in texto.split("\r\n") if not any(l.startswith(r) for r in linhas_remover)]
    texto = "\r\n".join(linhas)
    if trocar:
        texto = texto.replace(*trocar)
    return texto.encode("cp1252")


def _um(conn, sql, *args):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()


def test_historico_dedup_e_remocao(conn, cliente_para):
    go = "Lista_imoveis_GO.csv"

    # 1ª coleta: tudo novo
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    assert r.status == "ok" and r.contadores.novos == 4
    assert _um(conn, "select count(*) n from leitura")["n"] == 4

    # 2ª coleta idêntica: nada muda, nenhuma leitura nova
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    assert r.contadores.novos == 0 and r.contadores.alterados == 0 and r.contadores.iguais == 4
    assert _um(conn, "select count(*) n from leitura")["n"] == 4

    # leiloeiro revende o imóvel Caixa 1444400000001: mesma ficha de imóvel
    r = executar(FONTE_SELETORES, conn, cliente_para(mapa_leiloeiro()))
    assert r.status == "ok" and r.contadores.novos == 2
    par = _um(conn, """select count(distinct imovel_id) n from lote
                       where (fonte_id, id_externo) in (('caixa','1444400000001'), ('leiloeiro-teste','102'))""")
    assert par["n"] == 1
    with conn.cursor() as cur:  # as datas do exemplo já passaram, e a busca esconde leilão vencido
        cur.execute("update lote set data_praca2 = now() + interval '30 days' where data_praca2 is not null")
    conn.commit()
    atualizar_busca(conn)
    busca = _um(conn, """select v.n_fontes, v.lance_minimo from vw_busca v join lote l on l.imovel_id = v.imovel_id
                         where l.id_externo = '102'""")
    assert busca["n_fontes"] == 2
    com = _um(conn, """select v.comitente from vw_busca v join lote l on l.imovel_id = v.imovel_id
                       where l.id_externo = '102'""")
    assert com["comitente"] == "Caixa Econômica Federal"

    # preço cai num lote e outro some da lista: 1 alterado, 1 removido, histórico preservado
    df = _csv_df(linhas_remover=("1444400000003",), trocar=("275.000,00", "250.000,00"))
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): df, CAIXA.format("GO"): go}))
    assert r.status == "ok" and r.contadores.alterados == 1 and r.contadores.removidos == 1
    hist = _um(conn, """select array_agg(le.lance_minimo order by le.lida_em) precos from leitura le
                        join lote l on l.id = le.lote_id where l.id_externo = '1444400000002'""")
    assert [float(x) for x in hist["precos"]] == [275000.0, 250000.0]
    assert _um(conn, "select status from lote where id_externo = '1444400000003'")["status"] == "removido"

    # o lote volta: evento 'reaparecido'
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    ev = _um(conn, """select evento from leitura le join lote l on l.id = le.lote_id
                      where l.id_externo = '1444400000003' order by le.id desc limit 1""")
    assert ev["evento"] == "reaparecido"


def _criar_alerta_imovel(conn, imovel_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute("insert into users (email) values ('alerta-teste@exemplo.com') returning id")
        usuario_id = cur.fetchone()["id"]
        cur.execute(
            "insert into alerta (usuario_id, tipo, imovel_id) values (%s, 'imovel', %s) returning id",
            (usuario_id, imovel_id),
        )
        alerta_id = cur.fetchone()["id"]
    conn.commit()
    return alerta_id


def test_alerta_preco_data_suspensao_e_indisponibilidade(conn, cliente_para):
    go = "Lista_imoveis_GO.csv"
    executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    lote = _um(conn, "select id, imovel_id from lote where id_externo = '1444400000002'")
    _criar_alerta_imovel(conn, lote["imovel_id"])

    # outro imóvel sem alerta: mudança de preço não deve gerar evento
    outro = _um(conn, "select imovel_id from lote where id_externo = '1444400000001'")

    # preço cai no lote com alerta
    df = _csv_df(trocar=("275.000,00", "250.000,00"))
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): df, CAIXA.format("GO"): go}))
    assert r.status == "ok" and r.contadores.alterados >= 1
    ev = _um(
        conn,
        "select tipo, valor_anterior, valor_novo from evento_alerta where imovel_id = %s and tipo = 'preco'",
        lote["imovel_id"],
    )
    assert ev is not None and ev["tipo"] == "preco"
    assert float(ev["valor_anterior"]) == 275000.0 and float(ev["valor_novo"]) == 250000.0
    semev = _um(conn, "select count(*) n from evento_alerta where imovel_id = %s", outro["imovel_id"])
    assert semev["n"] == 0

    # imóvel some da lista: sem outro lote ativo, evento indisponível
    df2 = _csv_df(linhas_remover=("1444400000002",), trocar=("275.000,00", "250.000,00"))
    executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): df2, CAIXA.format("GO"): go}))
    ev2 = _um(
        conn,
        "select tipo from evento_alerta where imovel_id = %s and tipo = 'indisponivel'",
        lote["imovel_id"],
    )
    assert ev2 is not None


def test_coletor_quebrado_nao_apaga_nada(conn, cliente_para):
    go = "Lista_imoveis_GO.csv"
    executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    # layout mudou e só 1 de 4 lotes foi lido
    df = _csv_df(linhas_remover=("1444400000001", "1444400000002", "1444400000003"))
    r = executar({**FONTE_CAIXA, "uf": ["DF", "GO"]}, conn, cliente_para({CAIXA.format("DF"): df, CAIXA.format("GO"): go}))
    assert r.status == "parcial" and r.contadores.removidos == 0
    assert _um(conn, "select count(*) n from lote where status = 'ativo'")["n"] == 4

    # site fora do ar: execução com erro, nada removido
    r = executar(FONTE_CAIXA, conn, cliente_para({}))
    assert r.status == "erro"
    assert _um(conn, "select count(*) n from lote where status = 'ativo'")["n"] == 4


def test_leitura_parcial_encerra_so_lote_vencido_e_sumido(conn, cliente_para):
    go = "Lista_imoveis_GO.csv"
    executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): go}))
    with conn.cursor() as cur:
        # 1444400000001: sumiu há 10 dias e a praça passou há 20 -> encerra
        cur.execute("""update lote set ultimo_visto_em = now() - interval '10 days',
                       data_praca1 = now() - interval '20 days', data_praca2 = null where id_externo = '1444400000001'""")
        # 1444400000002: sumiu há 10 dias, mas a praça ainda não chegou -> continua ativo
        cur.execute("""update lote set ultimo_visto_em = now() - interval '10 days',
                       data_praca1 = now() + interval '20 days', data_praca2 = null where id_externo = '1444400000002'""")
        # 1444400000003: praça vencida, mas visto ontem -> continua ativo
        cur.execute("""update lote set ultimo_visto_em = now() - interval '1 day',
                       data_praca1 = now() - interval '20 days', data_praca2 = null where id_externo = '1444400000003'""")
    conn.commit()
    # leitura parcial: só 1 de 4 lotes foi lido (regra dos 50% impede a remoção geral)
    df = _csv_df(linhas_remover=("1444400000001", "1444400000002", "1444400000003"))
    r = executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): df, CAIXA.format("GO"): go}))
    assert r.status == "parcial" and r.contadores.removidos == 1
    assert _um(conn, "select status from lote where id_externo = '1444400000001'")["status"] == "removido"
    assert _um(conn, "select status from lote where id_externo = '1444400000002'")["status"] == "ativo"
    assert _um(conn, "select status from lote where id_externo = '1444400000003'")["status"] == "ativo"
    # o histórico fica: a remoção é uma leitura nova
    assert _um(conn, """select count(*) n from leitura le join lote l on l.id = le.lote_id
                        where l.id_externo = '1444400000001' and le.evento = 'removido'""")["n"] == 1


def test_historico_nao_repete_campos_pesados(conn, cliente_para):
    from coletor.repositorio import enxugar

    executar(FONTE_CAIXA, conn, cliente_para({CAIXA.format("DF"): "Lista_imoveis_DF.csv", CAIXA.format("GO"): "Lista_imoveis_GO.csv"}))
    lote_id = _um(conn, "select lote_id from leitura order by id limit 1")["lote_id"]
    snap = _um(conn, "select snapshot from leitura where lote_id = %s", lote_id)["snapshot"]
    with conn.cursor() as cur:
        magro = enxugar(cur, lote_id, snap)
        assert "descricao" not in magro and "dados" not in magro and magro["id_externo"] == snap["id_externo"]
        assert enxugar(cur, lote_id, {**snap, "descricao": "outra"})["descricao"] == "outra"
        assert enxugar(cur, lote_id, {**snap, "fotos": ["x"]})["fotos"] == ["x"]

