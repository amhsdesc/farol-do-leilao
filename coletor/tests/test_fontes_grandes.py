"""Superbid, Zuk, Sicoob (Resale) e Bradesco lidos por API/HTML, sem IA. Estruturas copiadas dos sites reais."""
from decimal import Decimal

from coletor.adaptadores import JsonApi, PostHtml
from coletor.normalizar import normalizar
from coletor.registro import carregar

SB = "https://offer-query.superbid.net/offers/"


def test_superbid_api(cliente_para):
    fonte = carregar()["superbid"]
    oferta = {"id": 5012922, "endDate": "2026-10-07 10:00:00", "store": {"name": "ANDRÉ LUIZ LEILÕES"},
              "seller": {"id": 2213659, "name": "BANCO DAYCOVAL S.A."},
              "offerDetail": {"currentMinBid": 603395.41}, "auction": {"modalityDesc": "Leilão"},
              "product": {"shortDesc": "Apartamento Cond. Trentino II, 44,15m², Joinville/SC",
                          "location": {"city": "Joinville - SC"}, "galleryJson": [{"link": "https://ms.sbwebservices.net/photos/a.jpg"}]}}
    cli = cliente_para({SB: {"offers": [oferta]}})
    lotes = list(JsonApi(fonte, cli).coletar())
    assert len(lotes) == 1
    n = normalizar(lotes[0], {})
    assert n.id_externo == "5012922" and n.url == "https://www.superbid.net/oferta/5012922"
    assert n.cidade == "Joinville" and n.uf == "SC" and n.tipo == "apartamento" and n.lance_minimo == Decimal("603395.41")
    assert n.comitente == "Daycoval"  # o vendedor está em seller.name; a loja (store.name) é o leiloeiro
    assert n.leiloeiro == "ANDRÉ LUIZ LEILÕES"


def test_superbid_loja_sold_nao_e_leiloeiro_nem_comitente(cliente_para):
    fonte = carregar()["superbid"]
    oferta = {"id": 5030001, "endDate": "2026-10-20 10:00:00", "store": {"name": "SOLD"},
              "seller": {"name": "Tribunal De Justica Do Estado De São Paulo"},
              "offerDetail": {"currentMinBid": 56000}, "auction": {"modalityDesc": "Leilão"},
              "product": {"shortDesc": "Sala comercial 19,66m² no Centro de Assis/SP", "location": {"city": "Assis - SP"}}}
    n = normalizar(list(JsonApi(fonte, cliente_para({SB: {"offers": [oferta]}})).coletar())[0], {})
    assert n.comitente == "Tribunal de Justiça de São Paulo" and n.leiloeiro == "Superbid Exchange"


def test_sicoob_resale_api(cliente_para):
    fonte = carregar()["sicoob-imoveis"]
    item = {"id_do_imovel": "IDR190571", "id_banco": "42532", "nome_imovel": "Lote, Residencial, Parque Flamboyant",
            "tipo_imovel": "Lote", "descricao": "Lote desocupado", "status_da_venda": "ativo", "data_melhor_proposta": "14/10/2026 11:00",
            "valores": {"valor_avaliado": 151300, "valor_venda": 145000},
            "endereco": {"endereco_completo": "Rua X, 123", "cidade": "Campos dos Goytacazes", "estado": "RJ"},
            "foto_capa": "https://d107brv7xtbumz.cloudfront.net/f14d"}
    url = "https://yfvun6xbh1.execute-api.us-east-2.amazonaws.com/prod/leilaosicoob/property/"
    cli = cliente_para({url: {"data": [item], "pagination": {"max_pages": 1}}})
    lotes = list(JsonApi(fonte, cli).coletar())
    n = normalizar(lotes[0], {})
    assert n.id_externo == "IDR190571" and n.uf == "RJ" and n.cidade == "Campos dos Goytacazes"
    assert n.url == "https://www.leilaosicoob.com.br/imovel/RJ/Campos-dos-Goytacazes/42532"
    assert n.lance_minimo == Decimal("145000") and n.valor_avaliacao == Decimal("151300") and n.modalidade == "venda_direta"


def test_bradesco_vitrine_sem_imoveis_e_com_imoveis(cliente_para):
    fonte = carregar()["bradesco-imoveis"]
    url = "https://api.vitrinebradesco.com.br/v1/auctions"
    assert list(JsonApi(fonte, cliente_para({url: {"total_pages": 0, "data": []}})).coletar()) == []
    item = {"guid": "g1", "name": "Casa em Barra do Garças", "slug": "casa-barra-1", "category": "Casa", "city": "Barra do Garças",
            "state": "MT", "price": 300000, "auction_date": "2026-10-20T13:00:00.000Z", "auctioneer": {"name": "Grupo Vip"}}
    lotes = list(JsonApi(fonte, cliente_para({url: {"total_pages": 1, "data": [item]}})).coletar())
    n = normalizar(lotes[0], {})
    assert n.uf == "MT" and n.tipo == "casa" and n.url.endswith("/auctions/casa-barra-1") and n.lance_minimo == Decimal("300000")


CARD = """<div class="card-property card_lotes_div"><div class="card-property-image-wrapper">
<a href="https://www.portalzuk.com.br/imovel/mg/itabirinha/moreira-sales/rua-jk-s-n/37613-234884" target="_blank"
 title=" em leilão - Rua JK, s/n - Itabirinha/MG - Banco Cooperativo Sicoob S.A. | Z37522"><img src="x"></a>
<span class="card-property-news"> Desocupado </span></div>
<div class="card-property-content"><ul class="card-property-prices"><li class="card-property-price"><span class="card-property-price-lote">Terreno</span></li>
<li><address class="card-property-address"><span style="font-weight: 600;"><a href="https://x/y">Itabirinha / MG</a> - Moreira Sales</span>
<span style="flex-basis: 100%;">Rua JK, s/n</span></address></li></ul>
<ul class="card-property-prices"><li class="card-property-price" data-pracas="1"><span class="card-property-price-label"> Valor </span>
<span class="card-property-price-value">R$ 112.000,00 <span class="card-property-price-percent">36</span></span>
<span class="card-property-price-data">09/10/2026 às 11:06</span></li></ul></div></div>"""


def test_zuk_post_html(cliente_para):
    fonte = carregar()["portal-zuk"]
    cli = cliente_para({
        "https://www.portalzuk.com.br/leilao-de-imoveis": '<html><form><input type="hidden" name="_token" value="tok9"></form></html>',
        "https://www.portalzuk.com.br/leilao-de-imoveis/mais": CARD,
    })
    lotes = list(PostHtml(fonte, cli).coletar())  # a 2ª página repete o mesmo card: fim da paginação
    assert len(lotes) == 1
    n = normalizar(lotes[0], {})
    assert n.id_externo == "37613-234884" and n.tipo == "terreno" and n.uf == "MG" and n.cidade == "Itabirinha"
    assert n.lance_minimo == Decimal("112000.00") and n.data_praca1.day == 9 and n.data_praca1.hour == 11
    assert "Sicoob" in (n.comitente or "")
    assert n.bairro == "Moreira Sales"


def test_json_api_pagina_por_offset_e_le_de_dentro_do_navegador(cliente_para):
    """API que pagina por offset (10 por página) e recusa quem não é navegador: `abrir_pagina` + `{deslocamento}`."""
    import httpx

    from coletor.http import Cliente
    fonte = {"id": "banco-exemplo", "nome": "Banco", "tipo": "json_api", "comitente": "Banco", "uf": "todas",
             "requisicao": {"url": "https://api.banco.com.br/imoveis", "metodo": "GET", "params": {"_offset": "{deslocamento}"},
                            "cabecalhos": {"x-api-key": "chave-publica"}, "abrir_pagina": "https://www.banco.com.br/",
                            "pagina_inicial": 1, "passo": 10, "paginas_max": 400},
             "itens": "content", "total_itens": "pagination.totalElements",
             "url_lote": "https://www.banco.com.br/details/{id}",
             "campos": {"id_externo": {"json": "dossie"}, "titulo": {"json": "descricao"}, "uf": {"json": "uf"},
                        "cidade": {"json": "cidade"}, "lance_minimo": {"json": "preco.valor"},
                        "fotos": {"json": "imagens[*].url"}}}
    item = {"id": 7993, "dossie": "02.05150", "descricao": "6 terrenos em Sorocaba", "uf": "SP", "cidade": "Sorocaba",
            "preco": {"valor": 18300000}, "imagens": [{"url": "https://banco/a.jpg"}, {"url": "https://banco/b.jpg"}]}
    pedidos = []

    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        assert req.headers["x-api-key"] == "chave-publica"
        off = int(req.url.params["_offset"])
        pedidos.append(off)
        itens = [dict(item, id=7993 + off + i, dossie=f"02.{5150 + off + i}") for i in range(10 if off < 20 else 3)]
        return httpx.Response(200, json={"content": itens, "pagination": {"totalElements": 23}})

    class ClienteComNavegadorFalso(Cliente):
        """Troca o Chromium por chamadas HTTP simuladas, mas passa pelo mesmo caminho do adaptador."""
        abertas: list = []

        def abrir_sessao_navegador(self, url, timeout_ms=60000):
            self.abertas.append(url)

        def json_via_navegador(self, metodo, url, params=None, cabecalhos=None, corpo=None):
            return self.requisitar(metodo, url, params=params, headers=cabecalhos).json()

        def fechar_sessao_navegador(self):
            self.abertas.append("fechada")

    cliente = ClienteComNavegadorFalso(intervalo=0, transport=httpx.MockTransport(handler))
    lotes = list(JsonApi(fonte, cliente).coletar())
    assert cliente.abertas == ["https://www.banco.com.br/", "fechada"]
    assert pedidos == [0, 10, 20] and len(lotes) == 23
    n = normalizar(lotes[0], {})
    assert n.id_externo == "02.5150" and n.url == "https://www.banco.com.br/details/7993"
    assert n.uf == "SP" and n.cidade == "Sorocaba" and n.lance_minimo == Decimal("18300000") and len(n.fotos) == 2


def test_hastapublica_le_a_api_json_do_site_sem_ia(cliente_para):
    fonte = carregar()["euclides-maraschi-junior"]
    assert fonte["tipo"] == "json_api"
    item = {"id": 104072, "titulo": "Imóvel comercial área construída 124,24m² - Pirituba - São Paulo/SP", "cidade": "São Paulo",
            "sigla": "SP", "status_efetivo": "disponivel", "dt_referencia": "2026-12-14T17:00:00.000Z",
            "valor_inicial": 530000, "valor_avaliacao": 530000, "comitente": "EMPRESARIAL",
            "leiloeiro_responsavel": "Silvia de Castro Marques",
            "link": "/lote/104072/imovel-comercial-area-construida-124-24m-pirituba-sao-paulo-sp"}
    outro = dict(item, id=104073, link="/lote/104073/terreno-x", titulo="Terreno 300m² - Porto Feliz/SP", cidade="Porto Feliz")
    cli = cliente_para({"https://www.hastapublica.com.br/api/busca": {"success": True, "data": [item, outro],
                                                                       "meta": {"page": 1, "totalPages": 1, "total": 2}}})
    lotes = list(JsonApi(fonte, cli).coletar())
    assert [l.id_externo for l in lotes] == ["104072", "104073"]
    n = normalizar(lotes[0], {})
    assert n.url == "https://www.hastapublica.com.br/lote/104072/imovel-comercial-area-construida-124-24m-pirituba-sao-paulo-sp"
    assert n.uf == "SP" and n.cidade == "São Paulo" and n.lance_minimo == Decimal("530000")
    assert n.leiloeiro == "Silvia de Castro Marques" and n.comitente == "Empresarial"



def test_globo_leiloes_le_a_lista_inertia_sem_ia_e_ignora_as_linhas_da_caixa():
    import html as _html
    import json as _json

    import httpx

    from .conftest import ClienteDeTeste

    fonte = carregar()["loemi-goncalves-santana"]
    assert fonte["tipo"] == "json_api"
    lote = {"id": 3796, "url": "https://balbinoleiloes.com.br/leiloes/lote-1-mt-gleba-mimoso/1679", "uf": "MT", "city": "Santo Antônio do Leverger",
            "neighborhood": None, "avaliation": "2.467.927,74", "full_title": "Lote 1 - MT - Santo Antônio do Leverger | Gleba - Mimoso - 98,91 ha",
            "subcategory": {"name": "Gleba"}, "partner": {"company": {"name": "TJMT"}, "type": {"name": "Alienação particular"}},
            "values": [{"status": 2, "price": "1.233.963,87", "end": "2026-10-28T19:00:00.000000Z"},
                       {"status": 1, "price": "999.000,00", "end": "2026-12-30T19:00:00.000000Z"}]}
    caixa = ["8444427335745", "SP", "BAURU", "PARQUE INDUSTRIAL MANCHESTER", "RUA X, N. SN", "86.579,58", "180.000,00"]
    proprio = {"id": 3911, "url": None, "slug": "lote-1-sp-sao-jose-do-rio-preto-vila-italia-apartamento-48m2", "uf": "SP", "city": "São José do Rio Preto",
               "avaliation": "300.000,00", "full_title": "Lote 1 - SP - São José do Rio Preto | Apartamento 48m2", "subcategory": {"name": "Apartamento"},
               "values": [{"status": 1, "price": "146.250,18", "end": "2026-12-30T19:00:00.000000Z"}]}
    paginas = {"1": {"data": [lote, proprio, caixa], "last_page": 211}, "2": {"data": [caixa], "last_page": 211}}
    vistos: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if str(req.url).endswith("/robots.txt"):
            return httpx.Response(404)
        if req.headers.get("x-inertia") != "true":  # página normal: traz a versão do site no data-page
            pagina = _html.escape(_json.dumps({"component": "Lots/List/Index", "version": "v123"}))
            return httpx.Response(200, text=f'<html><body><div id="app" data-page="{pagina}"></div></body></html>')
        assert req.headers["x-inertia-version"] == "v123"
        n = req.url.params["page"]
        vistos.append(n)
        return httpx.Response(200, json={"props": {"initialLots": paginas[n]}})

    cli = ClienteDeTeste(intervalo=0, transport=httpx.MockTransport(handler))
    lotes = list(JsonApi(fonte, cli).coletar())
    assert [l.id_externo for l in lotes] == ["3796", "3911"] and vistos == ["1", "2"]  # parou na página sem lote novo
    n = normalizar(lotes[0], {})
    assert n.url.startswith("https://balbinoleiloes.com.br/") and n.uf == "MT" and n.cidade == "Santo Antônio do Leverger"
    assert n.tipo == "rural"  # vem do nome da subcategoria (Gleba)
    assert n.valor_avaliacao == Decimal("2467927.74") and n.lance_minimo == Decimal("999000.00")  # lance = praça em andamento
    assert n.comitente == "Tribunal de Justiça de Mato Grosso"  # TJMT, padronizado pela normalização
    # lote do próprio site da Globo: sem "url" na lista, o endereço da ficha é montado com slug e id
    assert normalizar(lotes[1], {}).url == "https://globoleiloes.com.br/leiloes/lote-1-sp-sao-jose-do-rio-preto-vila-italia-apartamento-48m2/3911"


def test_uniao_imoveis_le_as_salas_pela_api_e_aceita_sala_vazia_204(cliente_para):
    import httpx
    from pathlib import Path
    import yaml
    from coletor.adaptadores import JsonApi

    fonte = yaml.safe_load((Path(__file__).parent.parent / "fontes" / "bancos" / "uniao-imoveis.yaml").read_text(encoding="utf-8"))
    item = {"id": 2898, "idItemEdital": 896, "valor": 31000, "sala": {"titulo": "Leilão"}, "dataSessao": "2027-02-01T10:00:00",
            "tipoImovel": {"nome": "Sala"}, "orgao": {"nome": "Secretaria do Patrimônio da União"},
            "endereco": {"estado": "PE", "cidade": "Recife", "bairro": "RECIFE", "cep": "50030130", "logradouro": "RUA DA ASSEMBLEIA",
                         "completo": "RUA DA ASSEMBLEIA, 67 - Sala 25 - RECIFE - CEP: 50030-130"}}
    chamadas = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/robots.txt"):
            return httpx.Response(404)
        sala = req.url.params.get("sala")
        chamadas.append((sala, req.url.params.get("page")))
        if sala == "leilao" and req.url.params.get("page") == "0":
            return httpx.Response(200, json={"content": [item], "totalPages": 1, "totalElements": 1})
        return httpx.Response(204)  # sala sem imóvel: sem corpo

    cli = type(cliente_para({}))(intervalo=0, transport=httpx.MockTransport(handler))
    adaptador = JsonApi(fonte, cli)
    lotes = list(adaptador.coletar())
    assert [c[0] for c in chamadas] == ["leilao", "concorrencia", "venda"]
    assert len(lotes) == 1 and not adaptador.erros
    l = lotes[0]
    assert l.id_externo == "2898" and l.uf == "PE" and l.cidade == "Recife"
    assert l.lance_minimo == 31000 and l.url == "https://imoveis.economia.gov.br/imovel/2898/896"


def test_freitas_le_lista_e_pagina_do_lote_sem_ia(cliente_para):
    from coletor.adaptadores import Seletores
    fonte = carregar()["freitas-leiloeiro"]
    assert fonte["tipo"] == "seletores"
    base = "https://www.freitasleiloeiro.com.br/Leiloes/PesquisarLotes"
    lote1 = "https://www.freitasleiloeiro.com.br/Leiloes/LoteDetalhes?leilaoId=8218&loteNumero=1"
    cli = cliente_para({base: "freitas_lista.html", lote1: "freitas_lote.html"})  # a 2ª página repete: fim da paginação
    lotes = list(Seletores(fonte, cli).coletar())
    assert len(lotes) == 2
    a, b = (normalizar(x, {}) for x in lotes)
    assert a.id_externo == "8218&loteNumero=1" and a.url == lote1
    assert a.uf == "BA" and a.cidade.lower() == "salvador" and a.lance_minimo == Decimal("208000.00")
    assert a.data_praca1.day == 21 and a.data_praca1.hour == 12
    assert a.tipo == "apartamento" and a.comitente == "Bradesco" and a.matricula == "62.906"
    assert a.ocupacao == "ocupado" and a.debitos_por_conta == "arrematante"
    assert a.leiloeiro == "Sérgio Villa Nova de Freitas"
    # o 2º lote não teve página: fica só com o que o card traz
    assert b.uf == "RN" and b.cidade.lower() in ("caicó", "caico") and b.lance_minimo == Decimal("45500.00")


def test_sodre_santoro_le_a_api_de_busca_sem_ia(cliente_para):
    fonte = {**carregar()["sodre-santoro"], "ativa": True}  # pausada em produção: a API recusa o robô (403); a leitura segue testada
    assert fonte["tipo"] == "json_api"
    lote = {"lot_id": 2790947, "auction_id": 28936, "lot_title": "apartamento - tucuruvi - são paulo - sp",
            "lot_description": "São Paulo/SP. Tucuruvi. Apartamento n° 73, situado na Rua Carlos Gomes n° 68, melhor descrito na Matrícula sob nº 97.950 do 15° Cartório de Registro de Imóveis de São Paulo/SP.",
            "lot_category": "apartamento", "lot_city": "são paulo", "lot_location": "são paulo / sp", "lot_neighborhood": "tucuruvi",
            "lot_street": "rua carlos gomes, 68", "lot_dormitories": "2", "bid_initial": "262500.00", "tj_praca_value": "0.00",
            "lot_praca_label": "1ª Praça", "auction_date_init": "2026-12-30 11:00:00", "lot_occupied": "ocupado",
            "lot_judicial_court": "8ª vara de execuções fiscais de são paulo-", "lot_judicial_process": "05484248019974036182",
            "auctioneer_name": "carolina lauro sodre santoro", "client_name": "comprei",
            "lot_pictures": ["https://photos.sodresantoro.com.br/imoveis/28936/2790947/a.JPG"]}
    segundo = {**lote, "lot_id": 3000001, "lot_praca_label": "2ª Praça", "tj_praca_value": "503158.00", "bid_initial": "352211.00",
               "lot_occupied": "indefinido", "lot_location": "campinas / sp", "lot_city": "campinas"}
    cli = cliente_para({"https://www.sodresantoro.com.br/api/search-lots": {"results": [lote, segundo], "total": 2}})
    lotes = list(JsonApi(fonte, cli).coletar())
    assert len(lotes) == 2
    a, b = (normalizar(x, {}) for x in lotes)
    assert a.id_externo == "2790947" and a.url == "https://leilao.sodresantoro.com.br/leilao/28936/lote/2790947/"
    assert a.uf == "SP" and a.tipo == "apartamento" and a.modalidade == "judicial" and a.lance_minimo == Decimal("262500.00")
    assert a.matricula == "97.950" and a.ocupacao == "ocupado" and a.praca_atual == 1
    assert a.data_praca1.day == 30 and a.data_praca1.hour == 11
    assert b.praca_atual == 2 and b.valor_avaliacao == Decimal("503158.00") and b.ocupacao == "nao_informado"


def test_superbid_sem_lance_atual_usa_o_preco_mostrado(cliente_para):
    """Tomada de preço: offerDetail sem currentMinBid, só reservedPrice; o site mostra `price`."""
    fonte = carregar()["superbid"]
    oferta = {"id": 5044420, "endDate": "2027-03-31 17:00:00", "price": 6231740, "store": {"name": "SOLD"},
              "seller": {"name": "Porto Seguro"},
              "offerDetail": {"id": 5044420, "reservedPrice": 6231740, "referenceValue": 6231740, "cutValue": 3115870},
              "auction": {"modalityDesc": "Tomada de preço"},
              "product": {"shortDesc": "Conjunto Corporativo 1.187m², Centro/SP", "location": {"city": "São Paulo - SP"}}}
    n = normalizar(list(JsonApi(fonte, cliente_para({SB: {"offers": [oferta]}})).coletar())[0], {})
    assert n.lance_minimo == Decimal("6231740")
