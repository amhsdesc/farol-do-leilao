from coletor.cli import sem_coleta_recente


class Cursor:
    def __init__(self, linhas):
        self.linhas = linhas

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        assert "status = 'ok'" in sql and "lotes_lidos > 0" in sql
        self.params = params

    def fetchall(self):
        return self.linhas


class Conexao:
    def __init__(self, linhas):
        self.c = Cursor(linhas)

    def cursor(self):
        return self.c


def test_reserva_so_entra_sem_coleta_boa_recente():
    fontes = [{"id": "a"}, {"id": "b"}]
    conn = Conexao([{"fonte_id": "a"}])
    assert sem_coleta_recente(conn, fontes) == [{"id": "b"}]
    assert conn.c.params == (12, ["a", "b"])
