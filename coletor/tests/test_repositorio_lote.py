"""Os lotes já gravados são lidos de uma vez por fonte: mesma decisão, muito menos consultas."""
from coletor import repositorio
from coletor.modelos import LoteBruto
from coletor.normalizar import normalizar
from coletor.repositorio import Contadores, Repositorio

FONTE = {"id": "f1", "nome": "F1", "tipo": "json_api"}


def _lote(i, lance=1000):
    return normalizar(LoteBruto(id_externo=str(i), titulo=f"Casa {i}", cidade="Brasília", uf="DF", lance_minimo=lance))


def _rodar(conn, lotes, cls=Repositorio):
    repo = cls(conn)
    repo.sincronizar_fonte(FONTE)
    eid, c = repo.iniciar_execucao("f1"), Contadores()
    eventos = [repo.gravar("f1", l, eid, c) for l in lotes]
    repo.finalizar_execucao(eid, "f1", c, 0, True)
    return eventos, c


def test_segunda_rodada_consulta_a_fonte_uma_vez(conn, monkeypatch):
    _rodar(conn, [_lote(i) for i in range(30)])
    consultas = []
    original = conn.cursor_factory

    class Conta(original):
        def execute(self, q, *a, **kw):
            if "dados from lote" in str(q):
                consultas.append(q)
            return super().execute(q, *a, **kw)

    monkeypatch.setattr(conn, "cursor_factory", Conta)
    eventos, c = _rodar(conn, [_lote(i) for i in range(30)])
    assert eventos == ["igual"] * 30 and c.iguais == 30
    assert len(consultas) == 1


def test_novo_alterado_e_id_repetido_na_mesma_rodada(conn):
    _rodar(conn, [_lote(1), _lote(2)])
    eventos, c = _rodar(conn, [_lote(1), _lote(2, 900), _lote(3), _lote(3), _lote(2, 900)])
    assert eventos == ["igual", "alterado", "novo", "igual", "igual"]
    assert (c.novos, c.alterados) == (1, 1)


def test_releitura_depois_do_prazo(conn, monkeypatch):
    monkeypatch.setattr(repositorio, "VALIDADE_LOTES_SEGUNDOS", -1)
    _rodar(conn, [_lote(1)])
    assert _rodar(conn, [_lote(1)])[0] == ["igual"]
