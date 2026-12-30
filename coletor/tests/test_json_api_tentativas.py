"""Erro 503 passageiro numa página não pode cortar a leitura (Superbid, 30/12/2026)."""
import httpx

from coletor.adaptadores.json_api import JsonApi
from coletor.http import Cliente


def test_insiste_no_503_pelo_numero_de_tentativas_da_fonte(monkeypatch):
    esperas: list[float] = []
    monkeypatch.setattr("coletor.http.time.sleep", esperas.append)
    pedidos: list[str] = []

    def responder(req: httpx.Request) -> httpx.Response:
        pedidos.append(str(req.url))
        if len(pedidos) <= 4:
            return httpx.Response(503)
        return httpx.Response(200, json={"offers": []})

    cliente = Cliente(intervalo=0, respeitar_robots=False, transport=httpx.MockTransport(responder))
    fonte = {"id": "teste", "tipo": "json_api", "itens": "offers",
             "requisicao": {"url": "https://api.exemplo.com.br/offers", "tentativas": 5}}
    adaptador = JsonApi(fonte, cliente)

    assert list(adaptador.coletar()) == []
    assert len(pedidos) == 5
    assert esperas == [5, 10, 20, 40]
