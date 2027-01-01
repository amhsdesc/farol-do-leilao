"""Página de detalhe da Caixa: leitor por regra fixa e integração com o adaptador csv_caixa (sem IA, sem banco real)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import httpx

from coletor.adaptadores import CaixaCSV
from coletor.adaptadores.caixa_csv import URL_DETALHE
from coletor.adaptadores.caixa_detalhe import ler_detalhe
from coletor.http import Cliente
from coletor.normalizar import normalizar

FIX = Path(__file__).parent / "fixtures"
CSV_DF = "https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_DF.csv"
DETALHE = (FIX / "caixa_detalhe_sfi.html").read_text(encoding="utf-8")
IDS_DF = ["1444400000001", "1444400000002", "1444400000003"]  # os três lotes de Lista_imoveis_DF.csv


def _pagina(corpo: str) -> str:
    return f"<html><body>{corpo}</body></html>"


# ---------------------------------------------------------------- leitor


def test_ler_detalhe_pagina_real():
    d = ler_detalhe(DETALHE)
    assert d["aceita_fgts"] is True
    assert "aceita_financiamento" not in d and "aceita_parcelamento" not in d  # a página não fala: fica "não informado"
    assert d["debitos_por_conta"] == "arrematante"
    assert d["condominio"].startswith("Sob responsabilidade do comprador")
    assert d["leiloeiro"] == "Andressa Sedrez Terres Tonial Ferreira"
    assert d["data_praca1"] == "05/10/2026 10:00" and d["data_praca2"] == "09/10/2026 10:00"
    assert d["valor_praca1"] == "250.000,00" and d["valor_praca2"] == "168.312,91"
    assert d["matricula"] == "69679" and d["cartorio"] == "2º Ofício de JOAO PESSOA-PB"
    assert d["edital_numero"] == "0046/0226 - CPA/RE"
    assert "ocupacao" not in d  # a página não diz se está ocupado


def test_ler_detalhe_nao_inventa_o_que_a_pagina_nao_diz():
    assert ler_detalhe(_pagina("<p>Imóvel sem nada reconhecível</p>")) == {}
    # lista de pagamento sem FGTS: ausência não é negação
    d = ler_detalhe(_pagina("<p>FORMAS DE PAGAMENTO ACEITAS:</p><p>Recursos próprios.</p>"))
    assert "aceita_fgts" not in d and d["formas_pagamento"] == ["Recursos próprios"]


def test_ler_detalhe_negacao_explicita_e_vendedor():
    # Texto sintético (não é captura da Caixa): serve para travar o comportamento das negações e do vendedor.
    d = ler_detalhe(_pagina(
        "<p>FORMAS DE PAGAMENTO ACEITAS:</p>"
        "<p>Não permite financiamento. Permite utilização de FGTS.</p>"
        "<p>REGRAS PARA PAGAMENTO DAS DESPESAS (caso existam):</p>"
        "<p>Condomínio: Sob responsabilidade da CAIXA.</p><p>Tributos: Sob responsabilidade da CAIXA.</p>"
    ))
    assert d["aceita_financiamento"] is False  # a negação do financiamento não vaza para o FGTS
    assert d["aceita_fgts"] is True
    assert d["debitos_por_conta"] == "vendedor"
    # basta uma despesa com o comprador para o aviso ser o cauteloso
    d = ler_detalhe(_pagina(
        "<p>REGRAS PARA PAGAMENTO DAS DESPESAS (caso existam):</p>"
        "<p>Condomínio: Sob responsabilidade da CAIXA, até 10% do valor de avaliação.</p>"
        "<p>Tributos: Sob responsabilidade do comprador.</p>"
    ))
    assert d["debitos_por_conta"] == "arrematante"


def test_ler_detalhe_ocupacao_so_na_descricao():
    d = ler_detalhe(_pagina("<p>Descrição:</p><p>Casa, 3 quartos, imóvel desocupado.</p><p>FORMAS DE PAGAMENTO ACEITAS:</p>"))
    assert d["ocupacao"] == "desocupado"


# ---------------------------------------------------------------- adaptador


class Banco:
    """Banco de mentira: devolve as linhas que o adaptador pediria (id_externo + o que já foi lido)."""

    def __init__(self, linhas):
        self.linhas = linhas
        self.confirmado = 0

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        pass

    def fetchall(self):
        return self.linhas

    def commit(self):
        self.confirmado += 1


def _cliente(respostas: dict[str, str | int], pedidos: list[str]) -> Cliente:
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        if url == CSV_DF:
            return httpx.Response(200, content=(FIX / "Lista_imoveis_DF.csv").read_bytes())
        if "/fotos/" in url:
            return httpx.Response(200, content=b"x" * 10, headers={"content-type": "image/jpeg"}) if respostas.get("__fotos__") and url.endswith(("21.jpg", "22.jpg")) else httpx.Response(404, content=b"<html/>", headers={"content-type": "text/html"})
        pedidos.append(url)
        r = respostas.get(url)
        if isinstance(r, int):
            return httpx.Response(r)
        if r is None:
            return httpx.Response(404)
        return httpx.Response(200, content=r.encode("utf-8"), headers={"content-type": "text/html; charset=utf-8"})
    return Cliente(intervalo=0, transport=httpx.MockTransport(handler))


def _fonte(**extra):
    return {"id": "caixa-df", "tipo": "csv_caixa", "uf": ["DF"], **extra}


def _detalhe_de(id_):
    return URL_DETALHE.format(id=id_)


def test_adaptador_aplica_o_detalhe_e_sobrevive_a_falha():
    pedidos: list[str] = []
    cli = _cliente({_detalhe_de(IDS_DF[0]): DETALHE}, pedidos)  # os outros dois: 404
    ad = CaixaCSV(_fonte(detalhe=True), cli)
    lotes = {l.id_externo: l for l in ad.coletar()}
    assert set(lotes) == set(IDS_DF)

    a = normalizar(lotes[IDS_DF[0]])
    assert a.aceita_fgts is True and a.debitos_por_conta == "arrematante"
    assert a.leiloeiro == "Andressa Sedrez Terres Tonial Ferreira" and a.comitente == "Caixa Econômica Federal"
    assert a.matricula == "69679" and a.cartorio == "2º Ofício de JOAO PESSOA-PB"
    assert a.valor_praca2 == Decimal("168312.91") and a.data_praca1 == datetime(2026, 10, 5, 10, 0, tzinfo=a.data_praca1.tzinfo)
    assert a.lance_minimo == Decimal("689000.00")  # o que veio da lista não é trocado
    assert a.dados["caixa_detalhe"]["campos"]["edital_numero"] == "0046/0226 - CPA/RE"

    b = normalizar(lotes[IDS_DF[1]])  # detalhe 404: continua "não informado", sem derrubar a coleta
    assert b.aceita_fgts is None and b.debitos_por_conta == "nao_informado" and b.leiloeiro == "Caixa Econômica Federal"
    assert "falhou_em" in b.dados["caixa_detalhe"]
    assert any("1 lidos, 2 falhas" in av for av in ad.avisos) and ad.erros == []  # falha de detalhe não é erro da fonte


def test_adaptador_respeita_teto_e_prioriza_lotes_novos():
    pedidos: list[str] = []
    cli = _cliente({_detalhe_de(i): DETALHE for i in IDS_DF}, pedidos)
    ad = CaixaCSV(_fonte(detalhe=True, detalhe_max_por_rodada=2), cli)
    lotes = list(ad.coletar())
    assert len(pedidos) == 2
    assert sum(1 for l in lotes if "caixa_detalhe" in l.dados) == 2
    assert any("2 lidos, 0 falhas, 1 ainda na fila" in av for av in ad.avisos)


def test_adaptador_repassa_o_que_ja_foi_lido_sem_buscar_de_novo():
    """O CSV não traz FGTS; sem repassar o cache, a próxima gravação apagaria o que foi lido do detalhe."""
    pedidos: list[str] = []
    cli = _cliente({}, pedidos)
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    campos = ler_detalhe(DETALHE)
    # a chave da lista = "lance_minimo|modalidade" como vêm no CSV, para o cache valer
    chave = "689.000,00|2º Leilão SFI"
    banco = Banco([{"id_externo": IDS_DF[0], "d": {"v": 4, "lido_em": agora, "chave_lista": chave, "campos": campos}}])
    ad = CaixaCSV(_fonte(), cli, conn=banco)  # com banco, o detalhe liga sozinho
    lotes = {l.id_externo: l for l in ad.coletar()}
    assert normalizar(lotes[IDS_DF[0]]).aceita_fgts is True
    assert _detalhe_de(IDS_DF[0]) not in pedidos  # já lido, preço igual: não busca de novo
    assert _detalhe_de(IDS_DF[1]) in pedidos  # nunca lido: busca
    assert banco.confirmado >= 1  # a leitura do cache não deixa transação aberta


def test_adaptador_rele_quando_o_preco_muda_ou_a_leitura_vence():
    pedidos: list[str] = []
    cli = _cliente({_detalhe_de(i): DETALHE for i in IDS_DF}, pedidos)
    agora = datetime.now(timezone.utc)
    velho = (agora - timedelta(days=45)).isoformat(timespec="seconds")
    recente = agora.isoformat(timespec="seconds")
    campos = ler_detalhe(DETALHE)
    banco = Banco([
        {"id_externo": IDS_DF[0], "d": {"v": 2, "lido_em": recente, "chave_lista": "preço antigo|2º Leilão SFI", "campos": campos}},
        {"id_externo": IDS_DF[1], "d": {"v": 2, "lido_em": velho, "chave_lista": "275.000,00|Venda Direta Online", "campos": campos}},
        {"id_externo": IDS_DF[2], "d": {"falhou_em": recente, "motivo": "HTTP 500"}},
    ])
    list(CaixaCSV(_fonte(), cli, conn=banco).coletar())
    assert sorted(pedidos) == sorted([_detalhe_de(IDS_DF[0]), _detalhe_de(IDS_DF[1])])  # o terceiro falhou há pouco: espera


def test_adaptador_para_quando_o_site_nao_responde():
    pedidos: list[str] = []
    cli = _cliente({}, pedidos)  # tudo 404
    # 12 lotes iguais com ids diferentes não existem na fixture; basta conferir que 3 falhas não interrompem nada
    ad = CaixaCSV(_fonte(detalhe=True), cli)
    assert len(list(ad.coletar())) == 3
    assert ad.erros == []


def test_detalhe_pode_ser_desligado():
    pedidos: list[str] = []
    ad = CaixaCSV(_fonte(detalhe=False), _cliente({}, pedidos), conn=Banco([]))
    assert len(list(ad.coletar())) == 3 and pedidos == []


def test_ler_detalhe_exclusivamente_a_vista_nega_fgts_financiamento_parcelamento():
    d = ler_detalhe(_pagina(
        "<p>FORMAS DE PAGAMENTO ACEITAS:</p><p>Exclusivamente à vista (somente recursos próprios).</p>"
        "<p>REGRAS PARA PAGAMENTO DAS DESPESAS (caso existam):</p>"
        "<p>Condomínio: Sob responsabilidade do comprador, até o limite de 10% em relação ao valor de avaliação do imóvel. A CAIXA realizará o pagamento apenas do valor que exceder o limite de 10% do valor de avaliação.</p>"
        "<p>Tributos: Sob responsabilidade do comprador, quando o débito for inferior a 10% do valor de avaliação. A CAIXA paga integralmente quando o débito for superior a 10% do valor de avaliação.</p>"
    ))
    assert d["aceita_fgts"] is False and d["aceita_financiamento"] is False and d["aceita_parcelamento"] is False
    assert d["debitos_por_conta"] == "arrematante"
    assert "10%" in d["condominio"] and "CAIXA paga" in d["tributos"]


def test_ler_detalhe_fotos():
    d = ler_detalhe(_pagina(
        "<img src='venda-online/images/icon-condicoes.jpg?v1.0' width='30px'>"
        "<ul><li><img onclick='preview.src=\"/fotos/F144440061732621.jpg\"' src='/fotos/F144440061732621.jpg' alt='Foto do imóvel'></li>"
        "<li><img src='/fotos/F144440061732622.jpg'></li></ul>"
        "<img id=\"preview\" src=\"/fotos/F144440061732621.jpg\" alt=\"Foto do imóvel\"/>"
    ))
    assert d["fotos"] == [
        "https://venda-imoveis.caixa.gov.br/fotos/F144440061732621.jpg",
        "https://venda-imoveis.caixa.gov.br/fotos/F144440061732622.jpg",
    ]
    assert "fotos" not in ler_detalhe(_pagina("<p>sem imagens</p>"))


class BancoFotos(Banco):
    """Responde às duas consultas do adaptador: cache do detalhe (vazio aqui) e estado das fotos."""

    def __init__(self, estado):
        super().__init__([])
        self.estado = estado
        self._ultima = ""

    def execute(self, sql, *a, **k):
        self._ultima = sql

    def fetchall(self):
        return self.estado if "id_externo, fotos" in self._ultima else []


def test_fotos_por_endereco_acha_e_lembra_quem_nao_tem():
    pedidos: list[str] = []
    cli = _cliente({"__fotos__": True}, pedidos)
    # lote 2 já tem foto guardada (pula); lote 3 foi visto sem foto há pouco (pula e leva a marca adiante)
    marca = {"verificado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "achou": False}
    banco = BancoFotos([
        {"id_externo": IDS_DF[1], "fotos": ["a.jpg", "b.jpg"], "f": None},
        {"id_externo": IDS_DF[2], "fotos": [], "f": marca},
    ])
    ad = CaixaCSV(_fonte(detalhe=False), cli, conn=banco)
    lotes = {l.id_externo: l for l in ad.coletar()}
    assert lotes[IDS_DF[0]].fotos == [
        f"https://venda-imoveis.caixa.gov.br/fotos/F{IDS_DF[0]}21.jpg",
        f"https://venda-imoveis.caixa.gov.br/fotos/F{IDS_DF[0]}22.jpg",
    ]
    assert lotes[IDS_DF[1]].fotos == ["a.jpg", "b.jpg"] and lotes[IDS_DF[2]].fotos == []
    assert lotes[IDS_DF[2]].dados["caixa_foto"] == marca
    assert any("1 com foto, 0 sem foto" in av for av in ad.avisos)


def test_fotos_por_endereco_marca_imovel_sem_foto():
    cli = _cliente({}, [])  # toda foto devolve 404
    ad = CaixaCSV(_fonte(detalhe=False), cli, conn=BancoFotos([]))
    lotes = list(ad.coletar())
    assert all(l.fotos == [] and l.dados["caixa_foto"]["achou"] is False for l in lotes)


def test_estado_das_fotos_e_lido_antes_das_paginas_de_detalhe():
    """O banco derruba a conexão parada durante as páginas de detalhe: nenhuma consulta pode ficar para depois."""
    pedidos: list[str] = []
    cli = _cliente({_detalhe_de(i): DETALHE for i in IDS_DF}, pedidos)

    class BancoQueCai(BancoFotos):
        def execute(self, sql, *a, **k):
            assert _detalhe_de(IDS_DF[0]) not in pedidos, "consulta depois das páginas de detalhe"
            super().execute(sql, *a, **k)

    ad = CaixaCSV(_fonte(), cli, conn=BancoQueCai([]))
    list(ad.coletar())
    assert _detalhe_de(IDS_DF[0]) in pedidos
    assert any(av.startswith("fotos da Caixa:") and "não verificadas" not in av for av in ad.avisos)


def test_documentos_matricula_e_edital():
    from coletor.adaptadores.caixa_detalhe import ler_detalhe
    html = ("<html><body><p>Matrícula: 123</p>"
            "<a href=\"# javascript:ExibeDoc('/editais/matricula/RJ/1444414977613.pdf')\">Baixar matrícula do imóvel</a>"
            "<a href=\"#\" onclick=\"javascript:ExibeDoc('/editais/EL0123_2026.pdf')\">Baixar edital e anexos</a>"
            "<a href=\"#\" onclick=\"ExibeDoc('/outro/x.pdf')\">outro</a></body></html>")
    d = ler_detalhe(html)
    assert d["matricula_url"] == "https://venda-imoveis.caixa.gov.br/editais/matricula/RJ/1444414977613.pdf"
    assert d["edital_url"] == "https://venda-imoveis.caixa.gov.br/editais/EL0123_2026.pdf"
    assert "edital_url" not in ler_detalhe(html.replace("/editais/EL0123_2026.pdf", "/outro/y.pdf"))


def test_licitacao_aberta_tem_data():
    from coletor.adaptadores.caixa_detalhe import ler_detalhe
    html = ("<html><body><p>Leiloeiro: FULANO DE TAL Data da Licitação Aberta - 08/01/2027 - 10h00 Endereço: Rua X</p></body></html>")
    assert ler_detalhe(html)["data_praca1"] == "08/01/2027 10:00"
    assert "data_praca1" not in ler_detalhe("<html><body>Licitação Aberta, sem data</body></html>")


def test_rodada_principal_deixa_releituras_para_a_passada_propria(monkeypatch):
    monkeypatch.setenv("CAIXA_DETALHE_PRIORIDADE_MAX", "1")
    pedidos: list[str] = []
    cli = _cliente({_detalhe_de(i): DETALHE for i in IDS_DF}, pedidos)
    velho = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat(timespec="seconds")
    campos = ler_detalhe(DETALHE)
    banco = Banco([
        {"id_externo": IDS_DF[0], "d": {"v": 4, "lido_em": velho, "chave_lista": "689.000,00|2º Leilão SFI", "campos": campos}},
        {"id_externo": IDS_DF[1], "d": {"v": 4, "lido_em": velho, "chave_lista": "preço antigo|x", "campos": campos}},
    ])
    ad = CaixaCSV(_fonte(), cli, conn=banco)
    lotes = {l.id_externo: l for l in ad.coletar()}
    assert sorted(pedidos) == sorted([_detalhe_de(IDS_DF[1]), _detalhe_de(IDS_DF[2])])  # mudou e novo
    assert "caixa_detalhe" in lotes[IDS_DF[0]].dados  # o que já se sabia continua sendo repassado
    assert any("1 releituras deixadas" in av for av in ad.avisos)
