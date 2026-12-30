"""Leitores sem IA (Mega Leilões, Seu Imóvel BB, Santander), sondagem de fontes vazias e cache com prazo de revisão."""
import json
from decimal import Decimal

from coletor.adaptadores import Automatico, Seletores
from coletor.normalizar import normalizar


def test_mega_leiloes_por_seletores_sem_ia(cliente_para):
    from coletor.registro import carregar
    fonte = carregar()["mega-leiloes"]
    assert fonte["tipo"] == "seletores"
    url = "https://www.megaleiloes.com.br/imoveis?pagina={}"
    cli = cliente_para({url.format(1): "mega_lista.html", url.format(2): "mega_lista.html"})  # 2ª repete: fim da paginação
    lotes = list(Seletores(fonte, cli).coletar())
    assert len(lotes) == 2
    a, b = (normalizar(x, {}) for x in lotes)
    assert a.id_externo == "X129793" and a.tipo == "casa" and a.uf == "SP" and a.cidade == "Aramina"
    assert a.modalidade == "extrajudicial" and a.lance_minimo == Decimal("205200.00")
    assert a.url == "https://www.megaleiloes.com.br/imoveis/casas/sp/aramina/casa-213-m2-santo-antonio-aramina-sp-x129793"
    assert a.data_praca1.day == 7 and a.data_praca1.hour == 12 and a.valor_praca1 == Decimal("205200.00")
    assert b.tipo == "apartamento" and b.modalidade == "judicial" and b.uf == "RJ"
    assert b.valor_praca1 == Decimal("937535.46") and b.valor_praca2 == Decimal("852151.57") and b.data_praca2.day == 9


def test_seu_imovel_bb_post_html(cliente_para):
    from coletor.adaptadores import PostHtml
    from coletor.registro import carregar
    fonte = carregar()["seu-imovel-bb"]
    card = """<div class="col-lg-3"><div class="card carta"><div class="foto-container"><a href="/imovel/id/12210">
      <div class="tipo"><i></i> Casa</div></a></div><div class="card-body"><a href="/imovel/id/12210"><div class="valor">Aceita BB?</div></a>
      <i class="compartilhar" onclick="_compartilhar('ID96670 ÁGUA BRANCA (PI)Descrição legal: Imóvel Urbano Residencial, Casa situada na Rua Projetada 08', 'http://seuimovelbb.com.br/imovel/id/12210');"></i>
      <div class="localidade"><i></i> Água Branca - PI</div><div class="leilao"><i></i> Leilão - ID 96670</div><div class="leilao"><i></i> Terça, 13/10 às 10h</div></div></div></div>
      <div class="col-lg-3"><div class="card carta"><a href="/imovel/id/12234"><div class="tipo">Prédio</div></a><a href="/imovel/id/12234"><div class="valor">R$ 127.000,00</div></a>
      <div class="localidade">Venâncio Aires - RS</div><div class="leilao">Venda direta - ID 5</div></div></div>"""
    cli = cliente_para({
        "https://seuimovelbb.com.br/catalogo/categoria/urbanos": '<html><div id="_cppnp">tok123</div></html>',
        "https://seuimovelbb.com.br/catalogo": {"lista": card, "imoveis": "2", "paginacao": ""},
    })
    lotes = list(PostHtml(fonte, cli).coletar())
    assert len(lotes) == 2
    a, b = (normalizar(x, {"comitente": "Banco do Brasil"}) for x in lotes)
    assert a.id_externo == "12210" and a.url == "https://seuimovelbb.com.br/imovel/id/12210"
    assert a.tipo == "casa" and a.uf == "PI" and a.cidade == "Água Branca" and a.modalidade == "outros"
    assert a.data_praca1 is not None and a.data_praca1.day == 13 and a.data_praca1.month == 10 and a.data_praca1.hour == 10
    assert "Imóvel Urbano Residencial" in a.descricao
    assert b.lance_minimo == Decimal("127000.00") and b.modalidade == "venda_direta" and b.tipo == "comercial"


def test_wordpress_rest_reaproveita_imovel_nao_modificado(conn):
    from coletor.adaptadores import WordpressRest
    ad = WordpressRest({"id": "x", "tipo": "wordpress_rest"}, None, conn=conn)
    assert ad._ler_cache("wp:u") is None
    ad._gravar_cache("wp:u", "2026-10-06T08:00:00", {"titulo": "A", "id_externo": "1"})
    assert ad._ler_cache("wp:u") == ("2026-10-06T08:00:00", {"titulo": "A", "id_externo": "1"})


def test_sondagem_classifica_fontes_vazias(cliente_para):
    from coletor.sondagem import sondar_fonte
    com = '<html><body><a href="/leilao/imovel/5501">x</a></body></html>'
    js = "<html><body><div id=root></div><script></script><script></script><script></script></body></html>"
    sem = "<html><body>" + "Nenhum imóvel disponível. " * 3 + "</body></html>"
    cli = cliente_para({"https://a.com.br/": com, "https://b.com.br/": js, "https://c.com.br/": sem})
    assert sondar_fonte({"id": "a", "tipo": "automatico", "inicio": ["https://a.com.br/"], "padrao_link_lote": r"/leilao/imovel/\d+"}, cli)["veredito"] == "lotes_no_html"
    assert sondar_fonte({"id": "b", "tipo": "automatico", "inicio": ["https://b.com.br/"]}, cli)["veredito"] == "js"
    assert sondar_fonte({"id": "c", "tipo": "automatico", "inicio": ["https://c.com.br/"]}, cli)["veredito"] == "sem_lotes"
    assert sondar_fonte({"id": "d", "tipo": "automatico", "inicio": ["https://d.com.br/"]}, cli)["veredito"] == "erro_http"


def test_cache_prazo_de_revisao_respeita_urgencia_e_conta_uso_por_fonte(conn):
    ad = Automatico({"id": "auto", "tipo": "automatico", "inicio": ["https://x.com.br"]}, None, conn=conn)
    ad._reservar_chamada_global()
    ad._reservar_chamada_global()
    with conn.cursor() as cur:
        cur.execute("select chamadas from llm_uso_fonte where fonte_id = 'auto'")
        assert cur.fetchone()["chamadas"] == 2
        cur.execute("insert into fonte (id, nome, tipo_adaptador) values ('auto', 'Auto', 'automatico') on conflict do nothing")
        cur.execute("insert into pagina_cache (url, hash_texto, extraido) values ('u1', 'h', '{}')")
        cur.execute("insert into lote (fonte_id, id_externo, url, status, hash_conteudo, data_praca1) values ('auto', '1', 'u1', 'ativo', 'x', now() + interval '60 days')")
    conn.commit()
    assert ad._cache_revisao("u1")["recente"] is True            # tranquila e lida há pouco: não relê
    with conn.cursor() as cur:
        cur.execute("update lote set data_praca1 = now() + interval '2 days'")
    conn.commit()
    assert ad._cache_revisao("u1")["recente"] is False           # leilão em 2 dias: urgente, confere sempre
    with conn.cursor() as cur:
        cur.execute("update lote set data_praca1 = now() + interval '60 days'")
        cur.execute("update pagina_cache set atualizado_em = now() - interval '10 days'")
    conn.commit()
    assert ad._cache_revisao("u1")["recente"] is False           # lida há mais de 3 dias: confere


def test_suaplataforma_descarta_veiculo_mesmo_com_leilao_de_imoveis():
    from coletor.adaptadores.suaplataforma import SuaPlataforma
    s = SuaPlataforma.__new__(SuaPlataforma)
    base = {"Leilao": "Leilão de imóveis e veículos", "ID_Leilao": 1, "ID_Leiloes_Lote": 2, "Cidade": "Serra Talhada", "UF": "PE"}
    assert s.converter({**base, "Categoria": "Veículos", "URLlote": "lote/veiculo-vw-crossfox/4745/"}, "https://x.com.br") is None
    assert s.converter({**base, "Categoria": "Casa", "URLlote": "lote/casa-hortolandia-sp/4701/"}, "https://x.com.br")


def test_mega_leiloes_le_comitente_e_dossie_na_pagina_do_lote(cliente_para):
    from coletor.dedup import chaves
    from coletor.registro import carregar
    fonte = carregar()["mega-leiloes"]
    url = "https://www.megaleiloes.com.br/imoveis?pagina={}"
    lote_a = "https://www.megaleiloes.com.br/imoveis/casas/sp/aramina/casa-213-m2-santo-antonio-aramina-sp-x129793"
    cli = cliente_para({url.format(1): "mega_lista.html", url.format(2): "mega_lista.html", lote_a: "mega_detalhe.html"})
    lotes = list(Seletores(fonte, cli).coletar())
    a = normalizar(lotes[0], {})
    assert a.comitente == "Santander"
    assert a.leiloeiro == "Fernando José Cerello G. Pereira"
    assert a.matricula == "134.482" and a.cartorio == "9 CRI DO RIO DE JANEIRO"
    assert "santander:218692" in chaves(a, "mega-leiloes")
    # o 2º lote não teve página: continua só com o que o card traz (não é descartado)
    assert len(lotes) == 2


def test_dedup_santander_junta_fonte_propria_e_mega():
    from coletor.dedup import chaves
    from coletor.modelos import Lote
    base = dict(id_externo="02.18692", url="https://x", uf="RJ", cidade="Rio de Janeiro")
    s = Lote(**base)
    m = Lote(**{**base, "id_externo": "X130257", "dados": {"dossie": "02.18692"}})
    assert "santander:218692" in chaves(s, "santander-imoveis")
    assert "santander:218692" in chaves(m, "mega-leiloes")


def test_flex_leiloes_softgt_sem_ia(cliente_para):
    """Flex Leilões (plataforma SoftGT): home com data/lance + pop-up de detalhe com avaliação, fotos e edital. Lote 3011 real."""
    from coletor.registro import carregar
    fonte = carregar()["jose-luiz-pereira-vizeu"]
    assert fonte["tipo"] == "seletores" and fonte["plataforma"] == "softgt"
    veiculo = '<html><head><base href="https://www.flexleiloes.com.br" /></head><body><div id="meta-categoria">VEÍCULOS LEVES</div><h2 class="texto-titulo3">GOL 1.0 - BRASÍLIA/DF</h2></body></html>'
    cli = cliente_para({
        "https://www.flexleiloes.com.br/": "flex_home.html",
        "https://www.flexleiloes.com.br/detalhe-lote/3011/1/": "flex_detalhe_3011.html",
        "https://www.flexleiloes.com.br/detalhe-lote/3015/1/": veiculo,
    })
    lotes = list(Seletores(fonte, cli).coletar())
    por_url = {x.url: x for x in lotes}
    # a home tem 12 cartões; só os que têm detalhe lido E categoria IMÓVEIS entram (o 3015 é "Bens Diversos"; os outros não foram mapeados)
    assert list(por_url) == ["https://www.flexleiloes.com.br/lotes/3011"]
    bruto = por_url["https://www.flexleiloes.com.br/lotes/3011"]
    assert bruto.id_externo == "udcf437ebe6973a99"  # mesmo id de antes (hash do endereço): não duplica o lote que já está no banco
    lote = normalizar(bruto, {})
    assert lote.titulo == "APARTAMENTO NA RUA 12 NORTE - ÁGUAS CLARAS/DF" and lote.tipo == "apartamento"
    assert lote.cidade == "Brasília" and lote.bairro == "Águas Claras" and lote.uf == "DF"  # regra do projeto, não "Taguatinga"
    assert lote.valor_avaliacao == Decimal("747000.00")
    assert lote.valor_praca1 == Decimal("747000.00") and lote.valor_praca2 == Decimal("373500.00")
    assert (lote.data_praca1.day, lote.data_praca1.month, lote.data_praca1.hour, lote.data_praca1.minute) == (2, 2, 17, 10)
    assert (lote.data_praca2.day, lote.data_praca2.month, lote.data_praca2.hour) == (5, 2, 17)
    assert lote.matricula == "176471" and lote.cartorio.startswith("3")
    assert lote.processo == "0703282-80.2017.8.07.0020"
    assert len(lote.fotos) == 6 and all(f.startswith("https://www.flexleiloes.com.br/arquivos/") for f in lote.fotos)
    assert lote.edital_url == "https://www.flexleiloes.com.br/arquivos/20261214_94869_3011.pdf"
    assert lote.ocupacao == "nao_informado"  # a fonte só diz "no estado de ocupação em que se encontram": não afirma nada


def test_flex_home_le_data_e_lance_de_cada_cartao_sem_detalhe():
    from bs4 import BeautifulSoup
    from coletor.adaptadores.extracao import Extrator
    from coletor.registro import carregar
    from .conftest import FIX
    lst = carregar()["jose-luiz-pereira-vizeu"]["listagem"]
    pagina = BeautifulSoup((FIX / "flex_home.html").read_text(encoding="utf-8"), "lxml")
    cards = {}
    for li in pagina.select(lst["item"]):
        ex = Extrator(li, url="https://www.flexleiloes.com.br/", pagina=pagina)
        cards[ex.campo(lst["link"])] = ex.campos(lst["campos"])
    assert len(cards) == 12
    c = cards["https://www.flexleiloes.com.br/detalhe-lote/3010/1/"]  # alienação particular (venda direta): uma data e um lance
    assert c["data_praca1"].startswith("21/01/2027") and c["valor_praca1"] == "176.000,00" and not c.get("data_praca2")
    assert "Aliena" in c["modalidade"]
    c = cards["https://www.flexleiloes.com.br/detalhe-lote/2994/1/"]  # três praças e nenhum valor publicado
    assert c["data_praca1"].startswith("01/02/2027") and not c.get("valor_praca1") and c["data_praca2"].startswith("16/02/2027")
    c = cards["https://www.flexleiloes.com.br/detalhe-lote/2999/1/"]  # valor da 2ª praça numa linha separada
    assert c["valor_praca1"] == "12.225,00" and c["valor_praca2"] == "6.112,50"
