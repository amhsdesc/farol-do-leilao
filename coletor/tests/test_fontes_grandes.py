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


def test_santander_api_nova_por_offset(cliente_para):
    import httpx

    from coletor.http import Cliente
    fonte = carregar()["santander-imoveis"]
    base = "https://api.shi.santander.com.br/v1/real_estate_auctions/real_estate_properties"
    item = {"realEstatePropertyId": 7993, "dossierNumber": "02.05150", "description": "6 terrenos em Sorocaba", "detailedDescription": "DESOCUPADO. Débitos a cargo do arrematante.",
            "buildingType": {"buildingTypeDescription": "Chácara Urbana"}, "propertyStatus": {"propertyStatusName": "ativo"},
            "coordinates": {"latitude": "-23.5116044", "longitude": "-47.3428634"},
            "postalAddress": {"fullAddress": "Rodovia Raposo Tavares, Km 106", "districtName": "ITANGUA", "city": {"cityName": "Sorocaba"}, "state": {"stateCode": "SP"}},
            "physicalCharacteristics": {"areaCharacteristics": {"landArea": 126068.82, "privateArea": 0, "totalArea": 0}, "quantityCharacteristics": {}},
            "registrationNumber": "54.822", "generalRealEstateRegistry": "2 CRI DE SOROCABA",
            "financialInformation": {"marketValue": {"amount": 28056000}}, "occupationStatus": {"occupationStatusName": "desocupado"},
            "saleInformation": {"minimumSalePrice": {"amount": 18300000}, "auctionStartDate": "2026-12-14T10:00:00",
                                "saleType": {"saleTypeDescription": "Leilão Público"}, "salePartner": {"salePartnerDescription": "Taba Leiloes Ltda"}},
            "images": [{"imageUrl": "https://shi.santander.com.br/properties/a.jpg"}, {"imageUrl": "https://shi.santander.com.br/properties/b.jpg"}]}
    pedidos = []

    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        assert req.headers["x-api-key"]
        off = int(req.url.params["_offset"])
        pedidos.append(off)
        itens = [dict(item, realEstatePropertyId=7993 + off + i, dossierNumber=f"02.{5150 + off + i}") for i in range(10 if off < 20 else 3)]
        return httpx.Response(200, json={"content": itens, "pagination": {"_limit": 10, "_offset": off, "totalElements": 23}})

    assert fonte["requisicao"]["abrir_pagina"] == "https://www.santanderimoveis.com.br/"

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
    assert cliente.abertas == ["https://www.santanderimoveis.com.br/", "fechada"]
    assert pedidos == [0, 10, 20] and len(lotes) == 23
    n = normalizar(lotes[0], {})
    assert n.id_externo == "02.5150" and n.url == "https://www.santanderimoveis.com.br/details/7993"
    assert n.uf == "SP" and n.cidade == "Sorocaba" and n.ocupacao == "desocupado"
    assert n.lance_minimo == Decimal("18300000") and n.valor_avaliacao == Decimal("28056000")
    assert n.leiloeiro == "Taba Leiloes Ltda" and len(n.fotos) == 2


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

