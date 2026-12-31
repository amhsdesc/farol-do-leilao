"""Se o banco derruba a conexão no meio da coleta, a fonte termina como erro (sem exceção) e o resto segue."""
from coletor import coleta


class ConexaoMorta:
    closed = False
    broken = True

    def rollback(self):
        raise RuntimeError("the connection is lost")


def test_desfazer_nao_levanta_com_conexao_morta():
    coleta._desfazer(ConexaoMorta())  # não pode propagar


def test_conexao_perdida_detecta_quebrada_e_fechada():
    assert coleta.conexao_perdida(ConexaoMorta())

    class Fechada:
        closed = True
        broken = False

    assert coleta.conexao_perdida(Fechada())

    class Viva:
        closed = False
        broken = False

    assert not coleta.conexao_perdida(Viva())


def test_viva_ou_nova_reabre_quando_a_conexao_caiu(monkeypatch):
    novas = []

    class Nova:
        closed = False
        broken = False

    monkeypatch.setattr(coleta, "conectar", lambda: novas.append(Nova()) or novas[-1])
    abertas: list = []
    r = coleta._viva_ou_nova(ConexaoMorta(), abertas)
    assert r is novas[0] and abertas == [r]


def test_viva_ou_nova_mantem_a_conexao_que_responde():
    class Viva:
        closed = False
        broken = False

        def execute(self, _):
            pass

        def commit(self):
            pass

    v, abertas = Viva(), []
    assert coleta._viva_ou_nova(v, abertas) is v and abertas == []


class ConexaoCaiuParada:
    """Banco derrubou a conexão parada: closed/broken ainda dizem que está ok, mas o primeiro uso falha."""
    closed = False
    broken = False

    def execute(self, *a, **k):
        raise RuntimeError("SSL connection has been closed unexpectedly")

    def rollback(self):
        raise RuntimeError("the connection is lost")


def test_fonte_que_nao_entrega_lote_fecha_a_execucao_em_conexao_nova(monkeypatch):
    """Site com timeout (nenhum lote) deixa a conexão parada por minutos: a execução tem de fechar numa nova."""
    finalizadas = []

    class RepoFalso:
        def __init__(self, conn):
            self.conn = conn

        def sincronizar_fonte(self, fonte): pass
        def iniciar_execucao(self, fonte_id): return 1
        def ativos(self, fonte_id): return 0

        def finalizar_execucao(self, *a):
            if isinstance(self.conn, ConexaoCaiuParada):
                raise RuntimeError("SSL connection has been closed unexpectedly")
            finalizadas.append(self.conn)
            return "erro"

    class AdaptadorVazio:
        padroes = {}
        erros: list = []
        avisos: list = []

        def __init__(self, *a, **k): pass
        def coletar(self): return iter(())

    class Nova:
        closed = False
        broken = False

        def close(self): pass

    class ClienteFalso:
        def __init__(self, *a, **k): pass
        def fechar(self): pass

    nova = Nova()
    monkeypatch.setattr(coleta, "Repositorio", RepoFalso)
    monkeypatch.setattr(coleta, "TIPOS", {"x": AdaptadorVazio})
    monkeypatch.setattr(coleta, "Cliente", ClienteFalso)
    monkeypatch.setattr(coleta, "conectar", lambda *a, **k: nova)
    coleta.executar({"id": "f", "tipo": "x"}, ConexaoCaiuParada())
    assert finalizadas == [nova]


def test_reconexao_tenta_de_novo_quando_a_rede_falha(monkeypatch):
    from coletor import coleta
    chamadas = []
    def conectar():
        chamadas.append(1)
        if len(chamadas) < 3:
            raise OSError("failed to resolve host")
        return "conexao"
    monkeypatch.setattr(coleta, "conectar", conectar)
    monkeypatch.setattr(coleta.time, "sleep", lambda s: None)
    assert coleta._conectar_com_tentativas() == "conexao" and len(chamadas) == 3


def test_reconexao_desiste_depois_das_tentativas(monkeypatch):
    import pytest
    from coletor import coleta
    monkeypatch.setattr(coleta, "conectar", lambda: (_ for _ in ()).throw(OSError("sem rede")))
    monkeypatch.setattr(coleta.time, "sleep", lambda s: None)
    with pytest.raises(OSError):
        coleta._conectar_com_tentativas()
