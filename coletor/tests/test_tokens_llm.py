from coletor.adaptadores.automatico import Automatico


class _Cur:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.log.append((sql, params))


class _Conn:
    def __init__(self, quebra=False):
        self.log, self.commits, self.rollbacks, self.quebra = [], 0, 0, quebra

    def cursor(self):
        if self.quebra:
            raise RuntimeError("banco fora")
        return _Cur(self.log)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _fonte(conn):
    a = Automatico.__new__(Automatico)  # sem __init__: só queremos o método
    a.conn = conn
    return a


def test_registra_tokens_somando_cache():
    c = _Conn()
    _fonte(c)._registrar_tokens({"input_tokens": 1000, "cache_read_input_tokens": 500, "cache_creation_input_tokens": 100, "output_tokens": 200})
    sql, params = c.log[0]
    assert "llm_uso_tokens" in sql and "'coletor'" in sql
    assert params[1] == 1600 and params[2] == 200 and c.commits == 1


def test_registro_de_tokens_nunca_derruba_a_coleta():
    c = _Conn(quebra=True)
    _fonte(c)._registrar_tokens({"input_tokens": 1, "output_tokens": 1})  # não levanta
    assert c.rollbacks == 1
    _fonte(None)._registrar_tokens({"input_tokens": 1})  # sem banco: ignora
