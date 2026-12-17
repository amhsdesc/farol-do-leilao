"""Presets de plataformas: leilao.pro lido sem IA a partir do site de qualquer leiloeiro."""
from decimal import Decimal

from coletor.adaptadores import Automatico
from coletor.normalizar import normalizar


def test_leilao_pro_sem_ia(cliente_para):
    fonte = {"id": "x", "nome": "X", "tipo": "automatico", "uf": ["MG"], "inicio": ["https://www.sitex.com.br"]}
    cli = cliente_para({
        "https://www.sitex.com.br": "leilaopro_lista.html",
        "https://www.sitex.com.br/leilao/lotes/imoveis?page_a=1": "leilaopro_lista.html",
        "https://www.sitex.com.br/leilao/lotes/imoveis?page_a=2": "leilaopro_lista.html",  # site sem paginação repete a 1ª: para aqui
    })
    a = Automatico(fonte, cli)  # sem chave de IA: se tentasse usar a IA, falharia
    lotes = list(a.coletar())
    assert a.chamadas_llm == 0 and len(lotes) == 1
    n = normalizar(lotes[0], {})
    assert n.id_externo == "533"
    assert n.url == "https://www.sitex.com.br/leilao/tjmg-8a-vara/lote_id/533"
    assert n.lance_minimo == Decimal("454907.52") and n.uf == "MG" and "Uberl" in (n.cidade or "")
    assert n.data_praca1.day == 7 and n.data_praca1.hour == 9


def test_suaplataforma_api_sem_ia(cliente_para):
    import httpx
    from coletor.http import Cliente
    from tests.conftest import transporte
    lote = {"ID_Leilao": 9, "ID_Leiloes_Lote": 10, "Leilao": "Terreno 34 - Birigui (SP)", "Categoria": "Terrenos",
            "LabelModalidade": "Extrajudicial", "Comitente": "FULANO", "Lote_Endereco": "Rodovia X", "Lote_Numero": "5555",
            "Lote_Bairro": "Park", "Cidade": "Birigui", "UF": "SP", "ValorAvaliacao": 350000,
            "URLlote": "lote/terreno-34/10/", "Fotos": [{"Foto": "a.jpeg"}],
            "GetLoteRealTime": [{"PracaAtual": 2, "ValorMinimoLancePrimeiraPraca": 350000, "ValorMinimoLanceSegundaPraca": 143500,
                                 "DataHoraEncerramentoPrimeiraPraca": "2026-06-30T12:15:00",
                                 "DataHoraEncerramentoSegundaPraca": "2026-07-29T12:15:00", "StatusLote": "Aberto para proposta"}]}
    carro = {"ID_Leilao": 1, "ID_Leiloes_Lote": 2, "Leilao": "Fiat Uno 2010", "Categoria": "Carros", "URLlote": "lote/x/2/",
             "GetLoteRealTime": [{}]}
    cli = cliente_para({"https://www.act.com.br/": "<html>suaplataformadeleilao</html>",
                        "https://www.act.com.br/ApiEngine/GetBusca/1/1/0": {"Lotes": [lote, carro], "PageIndexMax": 1}})
    from coletor.adaptadores import SuaPlataforma
    lotes = list(SuaPlataforma({"id": "act", "site": "https://www.act.com.br"}, cli).coletar())
    assert len(lotes) == 1  # o carro é ignorado
    n = normalizar(lotes[0], {})
    assert n.id_externo == "9-10" and n.tipo == "terreno" and n.uf == "SP" and n.cidade == "Birigui"
    assert n.lance_minimo == Decimal("143500") and n.valor_avaliacao == Decimal("350000")
    assert n.url == "https://www.act.com.br/lote/terreno-34/10/" and n.data_praca2.month == 7


def test_leilao_pro_le_todas_as_paginas_de_lotes_abertos(cliente_para):
    """Rafael Coutinho: 152 lotes em 4 páginas (?page_a=N); o preset lia só a primeira (40)."""
    def pagina(ids):
        cards = "".join(
            f'<div class="card-vertical"><div class="card-image"><img alt="Casa em Niterói - RJ"></div>'
            f'<h5 class="card-title"><a href="/leilao/casa-{i}/lote_id/{i}">x</a></h5><span class="bid-value">R$ 100.000,00</span></div>'
            for i in ids)
        return f"<html><body>{cards}</body></html>".encode()
    base = "https://www.sitey.lel.br"
    cli = cliente_para({
        base: pagina([1]),  # a home só serve para reconhecer a plataforma (lote_id/N)
        base + "/leilao/lotes/imoveis?page_a=1": pagina(range(1, 41)),
        base + "/leilao/lotes/imoveis?page_a=2": pagina(range(41, 81)),
        base + "/leilao/lotes/imoveis?page_a=3": pagina(range(81, 90)),
        base + "/leilao/lotes/imoveis?page_a=4": pagina([]),
    })
    fonte = {"id": "y", "nome": "Y", "tipo": "automatico", "uf": ["RJ"], "inicio": [base]}
    lotes = list(Automatico(fonte, cli).coletar())
    assert len(lotes) == 89 and lotes[-1].id_externo == "89"


def test_descobrir_links_ignora_edital_e_foto_mas_acha_o_lote(cliente_para):
    home = ('<html><body>'
            '<a href="/leilao/em-imbe-na-rua-passo-fundo-26-05-2026">lote</a>'
            '<a href="/venda-direta/bem_id/1359">lote</a>'
            '<a href="/uploads/media/documentos_leilao/0001/05/349103363d99.pdf">edital</a>'
            '<a href="/uploads/media/fotos_leilao/0001/05/foto1234.JPG">foto</a>'
            '</body></html>')
    base = "https://www.sitey.com.br"
    fonte = {"id": "z", "nome": "Z", "tipo": "automatico", "uf": ["RS"], "inicio": [base]}
    links = Automatico(fonte, cliente_para({base: home})).descobrir_links()
    assert links == [base + "/leilao/em-imbe-na-rua-passo-fundo-26-05-2026", base + "/venda-direta/bem_id/1359"]


def test_descobrir_links_entra_so_nos_eventos_de_imovel_e_respeita_base_href(cliente_para):
    # Marcus Vinícius: /leilao/<n>/<titulo> é o evento; o lote é /item/<n>/lote-NN/<titulo>, com <base href> na raiz
    base = "https://sitex.com.br"
    home = ('<html><body>'
            '<a href="leilao/751/2a-vara-processo-1-imovel-rural-15-hectares">evento imóvel</a>'
            '<a href="leilao/747/1a-vara-processo-2-50-000-telhas-tipo">evento telhas</a>'
            '</body></html>')
    evento = ('<html><head><base href="https://sitex.com.br/"></head><body>'
              '<a href="item/3833/lote-01/imovel-rural-15-hectares">lote</a>'
              '<a href="item/3833/lote-01/imovel-rural-15-hectares">lote de novo</a>'
              '</body></html>')
    fonte = {"id": "m", "nome": "M", "tipo": "automatico", "uf": ["MG"], "inicio": [base],
             "padrao_link_lote": r"/item/\d+/",
             "padrao_link_lista": r"/leilao/\d+/[^/?#]*(imovel|terreno)"}
    links = Automatico(fonte, cliente_para({base: home, base + "/leilao/751/2a-vara-processo-1-imovel-rural-15-hectares": evento})).descobrir_links()
    assert links == [base + "/item/3833/lote-01/imovel-rural-15-hectares"]


def test_eventos_sao_lotes_desliga_o_filtro_de_evento_so_na_fonte_que_pede():
    sem = Automatico({"id": "a", "nome": "A", "tipo": "automatico", "inicio": ["https://s.com.br"]}, None)
    com = Automatico({"id": "b", "nome": "B", "tipo": "automatico", "inicio": ["https://s.com.br"], "eventos_sao_lotes": True}, None)
    assert sem._e_evento("https://s.com.br/leilao/83") is True
    assert com._e_evento("https://s.com.br/leilao/83") is False


def test_suaplataforma_usa_o_dominio_final_quando_o_site_redireciona_para_www(cliente_para):
    # ACT Leilões: actleiloes.com.br → 301 → www.actleiloes.com.br. POST no domínio sem www seguiria o redirecionamento como GET (405).
    import httpx
    from coletor.adaptadores import SuaPlataforma

    lote = {"ID_Leilao": 7, "ID_Leiloes_Lote": 9, "Leilao": "Casa em Jundiaí", "Categoria": "Casas", "URLlote": "lote/casa/9/",
            "UF": "SP", "Cidade": "Jundiaí", "ValorAvaliacao": 300000,
            "GetLoteRealTime": [{"PracaAtual": 1, "ValorMinimoLancePrimeiraPraca": 300000, "StatusLote": "Aberto"}]}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        if req.url.host == "actleiloes.com.br":
            return httpx.Response(301, headers={"location": url.replace("//actleiloes.", "//www.actleiloes.")})
        if req.method == "GET" and url == "https://www.actleiloes.com.br/":
            return httpx.Response(200, text="<html>suaplataformadeleilao</html>")
        if req.method == "POST" and url == "https://www.actleiloes.com.br/ApiEngine/GetBusca/1/1/0":
            return httpx.Response(200, json={"Lotes": [lote], "PageIndexMax": 1})
        return httpx.Response(405, text="método não permitido: " + req.method + " " + url)

    cli = type(cliente_para({}))(intervalo=0, transport=httpx.MockTransport(handler))
    fonte = {"id": "act", "nome": "ACT", "site": "https://actleiloes.com.br"}
    sp = SuaPlataforma(fonte, cli)
    lotes = list(sp.coletar())
    assert len(lotes) == 1 and not sp.erros


def test_kleiloes_segue_a_paginacao_da_lista_de_imoveis_e_pega_so_links_de_lote(cliente_para):
    from coletor.registro import carregar
    fonte = carregar()["werno-klockner-junior"]
    lista = "https://www.kleiloes.com.br/lotes?categoria=Im%C3%B3veis"
    p1 = ('<html><body><a href="/lote/57974-imovel-sao-jorge-do-ivai-pr">a</a><a href="/lote/58661-imovel-guaratuba-pr">b</a>'
          '<a href="/lotes?categoria=Ve%C3%ADculos">veículos</a><a href="/lotes?categoria=Im%C3%B3veis&page=2">2</a></body></html>')
    p2 = '<html><body><a href="/lote/57874-parte-ideal-imovel-em-maringa-pr">c</a></body></html>'
    cli = cliente_para({lista: p1, lista + "&page=2": p2})
    links = Automatico(fonte, cli).descobrir_links()
    assert [l.rsplit("/", 1)[1] for l in links] == ["57974-imovel-sao-jorge-do-ivai-pr", "58661-imovel-guaratuba-pr", "57874-parte-ideal-imovel-em-maringa-pr"]


def test_cassiano_trata_cada_leilao_como_lote(cliente_para):
    from coletor.registro import carregar
    fonte = carregar()["glener-brasil-cassiano"]
    agenda = "https://leiloesbrasilcassiano.com.br/leilao/agenda/"
    html = ('<html><body><a href="https://leiloesbrasilcassiano.com.br/leiloes/leilao/leilao-vara-x-mg-1/">x</a>'
            '<a href="/leilao/comitentes/">comitentes</a></body></html>')
    links = Automatico(fonte, cliente_para({agenda: html})).descobrir_links()
    assert links == ["https://leiloesbrasilcassiano.com.br/leiloes/leilao/leilao-vara-x-mg-1/"]
