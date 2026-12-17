"""Retenção do histórico (banco real; roda com TEST_DATABASE_URL)."""
from coletor import retencao
from coletor.banco import migrar


def _lote(cur, id_externo, status, visto_ha_dias):
    cur.execute("insert into fonte (id, nome, tipo_adaptador) values ('f', 'F', 'seletores') on conflict do nothing")
    cur.execute(
        """insert into lote (fonte_id, id_externo, status, lance_minimo, hash_conteudo, ultimo_visto_em)
           values ('f', %s, %s, 100, 'h', now() - make_interval(days => %s)) returning id""",
        (id_externo, status, visto_ha_dias),
    )
    return cur.fetchone()["id"]


def _leituras(cur, lote_id, valores):
    for i, (ev, lance, praca) in enumerate(valores):
        cur.execute(
            """insert into leitura (lote_id, evento, hash_conteudo, status, lance_minimo, praca_atual, snapshot, lida_em)
               values (%s, %s, 'h', 'ativo', %s, %s, '{"descricao":"x"}', now() - make_interval(days => %s))""",
            (lote_id, ev, lance, praca, 200 - i),
        )


def test_resume_so_o_que_saiu_ha_mais_de_90_dias(conn):
    with conn.cursor() as cur:
        velho = _lote(cur, "velho", "removido", 120)
        recente = _lote(cur, "recente", "removido", 10)
        ativo = _lote(cur, "ativo", "ativo", 200)
        for l in (velho, recente, ativo):
            _leituras(cur, l, [("novo", 1000, 1), ("alterado", 800, 2), ("removido", None, None)])
    conn.commit()

    p = retencao.previa(conn, 90)
    assert (p["lotes"], p["leituras"]) == (1, 3)
    with conn.cursor() as cur:
        cur.execute("select count(*) n from leitura")
        assert cur.fetchone()["n"] == 9  # a prévia não mexe em nada

    r = retencao.aplicar(conn, 90)
    assert r == {"lotes": 1, "leituras": 3}
    with conn.cursor() as cur:
        cur.execute("select lote_id, count(*) n from leitura group by 1")
        assert {x["lote_id"]: x["n"] for x in cur.fetchall()} == {recente: 3, ativo: 3}
        cur.execute("select * from lote_resumo")
        (res,) = cur.fetchall()
        assert res["lote_id"] == velho and res["n_leituras"] == 3
        assert (res["lance_inicial"], res["lance_final"], res["lance_menor"], res["lance_maior"]) == (1000, 800, 800, 1000)
        assert res["praca_final"] == 2 and res["removido_em"] is not None
        cur.execute("select count(*) n from lote where id = %s", (velho,))
        assert cur.fetchone()["n"] == 1  # o lote fica


def test_reaparecido_depois_da_retencao_grava_snapshot_completo_e_soma_no_resumo(conn):
    from coletor.repositorio import enxugar
    with conn.cursor() as cur:
        l = _lote(cur, "x", "removido", 100)
        _leituras(cur, l, [("novo", 1000, 1), ("removido", None, None)])
    conn.commit()
    retencao.aplicar(conn, 90)
    with conn.cursor() as cur:
        # sem leitura anterior: nada é enxugado, o snapshot entra inteiro
        assert enxugar(cur, l, {"descricao": "x", "fotos": ["a"]}) == {"descricao": "x", "fotos": ["a"]}
        _leituras(cur, l, [("reaparecido", 900, 2), ("removido", None, None)])
        cur.execute("update lote set ultimo_visto_em = now() - interval '100 days' where id = %s", (l,))
    conn.commit()
    retencao.aplicar(conn, 90)
    with conn.cursor() as cur:
        cur.execute("select n_leituras, lance_inicial, lance_final, lance_menor, lance_maior from lote_resumo where lote_id = %s", (l,))
        r = cur.fetchone()
    assert (r["n_leituras"], r["lance_inicial"], r["lance_final"], r["lance_menor"], r["lance_maior"]) == (4, 1000, 900, 900, 1000)


def test_migracao_e_idempotente(conn):
    migrar(conn)
