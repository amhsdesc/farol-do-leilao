"""Geocodificação em duas passadas: cidade para todos primeiro, endereço/bairro depois."""
import httpx

from coletor.geocodificar import Geocodificador, consultas


class FakeCur:
    def __init__(self, banco):
        self.b, self.res = banco, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        s = " ".join(sql.split())
        if s.startswith("select lat, lon, resposta from geocache"):
            r = self.b.cache.get(params[0])
            self.res = [r] if r else []
        elif s.startswith("insert into geocache"):
            self.b.cache.setdefault(params[0], {"lat": params[1], "lon": params[2], "resposta": {}})
        elif "where i.geom is null" in s:
            self.res = [im for im in self.b.imoveis.values() if im["geom"] is None and im["cidade"] and im["uf"]]
        elif "i.geo_precisao in ('cidade', 'bairro')" in s:
            self.res = [{**im, "geo_precisao": im["precisao"]} for im in self.b.imoveis.values() if im["precisao"] in ("cidade", "bairro") and im["endereco"]]
        elif "i.geo_precisao = 'cidade'" in s:
            self.res = [im for im in self.b.imoveis.values() if im["precisao"] == "cidade"]
        elif s.startswith("update imovel set geom"):
            lon, lat, precisao, id_ = params
            self.b.imoveis[id_].update(geom=(lat, lon), precisao=precisao)

    def fetchall(self):
        return self.res

    def fetchone(self):
        return self.res[0] if self.res else None


class FakeConn:
    def __init__(self, imoveis):
        self.imoveis = {i["id"]: {**i, "geom": None, "precisao": None} for i in imoveis}
        self.cache = {}

    def cursor(self):
        return FakeCur(self)

    def commit(self):
        pass


def _transporte(so_cidade: bool):
    pedidos = []

    def h(req: httpx.Request):
        q = req.url.params["q"]
        pedidos.append(q)
        if so_cidade and q.count(",") > 2:  # endereço/bairro: o Nominatim não acha
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"lat": "-30.1", "lon": "-51.2", "type": "city"}])

    return httpx.MockTransport(h), pedidos


def test_consultas_terminam_na_cidade():
    c = consultas({"cidade": "Mato Leitão", "uf": "RS", "bairro": "Vila Nova", "endereco": "Rua A, 10"})
    assert [p for _, p in c] == ["endereco", "rua", "bairro", "cidade"]
    assert c[0][0] == "Rua A, 10, Mato Leitão, RS, Brasil"


def test_primeira_passada_poe_todos_no_mapa_pela_cidade():
    conn = FakeConn([
        {"id": 1, "endereco": "Rua A, 10", "bairro": "Centro", "cidade": "Mato Leitão", "uf": "RS"},
        {"id": 2, "endereco": "Rua B, 20", "bairro": None, "cidade": "Mato Leitão", "uf": "RS"},
    ])
    t, pedidos = _transporte(so_cidade=True)
    r = Geocodificador(conn, transport=t, intervalo=0).executar()
    assert all(i["geom"] is not None for i in conn.imoveis.values())
    assert r["cidade"] == 2 and r["refinados"] == 0
    # a cidade foi consultada uma vez só (a segunda veio do cache)
    assert sum(1 for q in pedidos if q == "Mato Leitão, RS, Brasil") == 1


def test_segunda_passada_refina_e_nao_repete_o_que_ja_falhou():
    conn = FakeConn([{"id": 1, "endereco": "Rua A, 10", "bairro": "Centro", "cidade": "Mato Leitão", "uf": "RS"}])
    t, pedidos = _transporte(so_cidade=True)
    g = Geocodificador(conn, transport=t, intervalo=0)
    g.executar()
    n = len(pedidos)
    g.executar()  # nada novo: as consultas de endereço/bairro que falharam estão no cache
    assert len(pedidos) == n
    assert conn.imoveis[1]["precisao"] == "cidade"


def test_refina_quando_o_endereco_e_achado():
    conn = FakeConn([{"id": 1, "endereco": "Rua A, 10", "bairro": None, "cidade": "Mato Leitão", "uf": "RS"}])
    conn.imoveis[1].update(geom=(-30.0, -51.0), precisao="cidade")
    t, _ = _transporte(so_cidade=False)
    r = Geocodificador(conn, transport=t, intervalo=0).executar()
    assert r["refinados"] == 1 and conn.imoveis[1]["precisao"] == "endereco"


def test_respeita_o_tempo_maximo():
    conn = FakeConn([{"id": i, "endereco": None, "bairro": None, "cidade": f"C{i}", "uf": "RS"} for i in range(1, 6)])
    t, pedidos = _transporte(so_cidade=False)
    Geocodificador(conn, transport=t, intervalo=0).executar(max_segundos=-1)
    assert pedidos == []


def test_imovel_sem_uf_nao_derruba_a_rodada():
    from coletor.geocodificar import consultas as _c
    assert _c({"cidade": "Mato Leitão", "uf": None}) == []
    conn = FakeConn([
        {"id": 1, "endereco": None, "bairro": None, "cidade": "Mato Leitão", "uf": None},
        {"id": 2, "endereco": None, "bairro": None, "cidade": "Gramado", "uf": "RS"},
    ])
    # mesmo que a consulta de pendentes devolva o imóvel sem UF, a rodada segue
    g = Geocodificador(conn, transport=_transporte(False)[0], intervalo=0)
    g.pendentes = lambda limite: list(conn.imoveis.values())
    r = g.executar()
    assert r["falhou"] == 1 and r["cidade"] == 1


def test_consultas_limpam_o_que_atrapalha_o_nominatim():
    c = dict(consultas({
        "cidade": "Itaguaí", "uf": "RJ", "bairro": "Jd N Sra Auxiliadora (Distrito X)",
        "endereco": "RUA FRANQUILIM RODRIGUES GOMES, N. 0, CS 9, LT 01, QD 46, Brisa Mar",
    }))
    assert "Rua Franquilim Rodrigues Gomes, Itaguaí, RJ, Brasil" in c          # sem "N. 0, CS 9, LT 01, QD 46"
    assert "Jardim Nossa Senhora Auxiliadora, Itaguaí, RJ, Brasil" in c         # abreviação aberta, sem "(Distrito X)"
    assert "Distrito X, Itaguaí, RJ, Brasil" in c                              # o "pai" entre parênteses fica de reserva


def test_brasilia_usa_a_regiao_administrativa_dos_parenteses_e_o_titulo():
    c = [q for q, _ in consultas({"cidade": "Brasilia", "uf": "DF", "bairro": "Setor Meireles (Santa Maria)", "endereco": "AVENIDA MONUMENTAL, N. SN"})]
    assert "Santa Maria, Brasilia, DF, Brasil" in c
    sem_bairro = [q for q, _ in consultas({"cidade": "Brasilia", "uf": "DF", "bairro": None, "endereco": None, "titulo": "Leilão Judicial: Casa 144m² em Ceilândia Norte - DF"})]
    assert sem_bairro[0] == "Ceilândia Norte, Brasilia, DF, Brasil"


def test_quadra_nao_vira_consulta_de_endereco():
    c = consultas({"cidade": "Brasilia", "uf": "DF", "bairro": None, "endereco": "QUADRA QR 412, N. SN, Apto 1107"})
    assert [p for _, p in c] == ["cidade"]


def test_bairro_e_buscado_dentro_da_cidade_e_melhora_o_ponto():
    conn = FakeConn([{"id": 1, "endereco": None, "bairro": "Vila Nova", "cidade": "Mato Leitão", "uf": "RS"}])
    pedidos = []

    def h(req: httpx.Request):
        pedidos.append(dict(req.url.params))
        return httpx.Response(200, json=[{"lat": "-29.9", "lon": "-52.1", "type": "suburb"}])

    r = Geocodificador(conn, transport=httpx.MockTransport(h), intervalo=0).executar()
    assert conn.imoveis[1]["precisao"] == "bairro" and r["bairro"] == 1
    do_bairro = [p for p in pedidos if p["q"].startswith("Vila Nova")][0]
    assert do_bairro["bounded"] == "1" and "viewbox" in do_bairro      # só dentro da cidade
    assert "viewbox" not in [p for p in pedidos if p["q"] == "Mato Leitão, RS, Brasil"][0]
