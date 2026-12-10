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
