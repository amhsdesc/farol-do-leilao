from datetime import datetime
from decimal import Decimal

import pytest

from coletor import normalizar as n
from coletor.modelos import LoteBruto


@pytest.mark.parametrize("entrada,esperado", [
    ("R$ 1.234.567,89", Decimal("1234567.89")),
    ("689.000,00", Decimal("689000.00")),
    ("450.000", Decimal("450000")),
    ("49.54", Decimal("49.54")),
    ("45,12 m²", Decimal("45.12")),
    (1234.5, Decimal("1234.5")),
    ("1,234,567.89", Decimal("1234567.89")),
    ("sem valor", None),
    (None, None),
])
def test_numero(entrada, esperado):
    assert n.numero(entrada) == esperado


def test_data_hora_formatos():
    assert n.data_hora("10/11/2026 às 14h00") == datetime(2026, 11, 10, 14, 0, tzinfo=n.FUSO)
    assert n.data_hora("24/11/2026 14:30") == datetime(2026, 11, 24, 14, 30, tzinfo=n.FUSO)
    assert n.data_hora("2026-11-05T15:00:00").hour == 15
    assert n.data_hora("5 de novembro de 2026").month == 11
    assert n.data_hora("em breve") is None


@pytest.mark.parametrize("texto,tipo", [
    ("Apartamento, 49.54 de área", "apartamento"),
    ("Casa térrea", "casa"),
    ("Chácara em Planaltina", "rural"),
    ("Terreno urbano", "terreno"),
    ("Sala comercial", "comercial"),
    ("Veículo", "outros"),
])
def test_tipo(texto, tipo):
    assert n.tipo(texto) == tipo


@pytest.mark.parametrize("texto,mod", [
    ("2º Leilão SFI", "extrajudicial"),
    ("Venda Direta Online", "venda_direta"),
    ("Licitação Aberta", "licitacao"),
    ("Leilão Judicial - 5ª Vara", "judicial"),
    ("Leilão Extrajudicial (Lei 9.514/97)", "extrajudicial"),
])
def test_modalidade(texto, mod):
    assert n.modalidade(texto) == mod


def test_ocupacao_so_afirma_o_que_a_fonte_diz():
    assert n.ocupacao("Imóvel ocupado") == "ocupado"
    assert n.ocupacao("Imóvel desocupado") == "desocupado"
    assert n.ocupacao("Apartamento de 3 quartos") == "nao_informado"


def test_uf():
    assert n.uf("df") == "DF"
    assert n.uf("Goiás") == "GO"
    assert n.uf("Águas Claras / DF") == "DF"
    assert n.uf("XX") is None


def test_endereco_normalizado():
    assert n.endereco_normalizado("SQN 408 Bl. X Apto 101") == "sqn 408 bloco x apartamento 101"
    assert n.endereco_normalizado("R. 25 Norte, nº 5") == "rua 25 norte 5"


def test_extrair_da_descricao_caixa():
    d = n.extrair_da_descricao("Apartamento, 105.20 de área total, 98.00 de área privativa, 0.00 de área do terreno, 3 qto(s), 1 vaga(s) de garagem.")
    assert d["area_privativa"] == Decimal("98.00")
    assert d["area_total"] == Decimal("105.20")
    assert "area_terreno" not in d
    assert d["quartos"] == 3 and d["vagas"] == 1


def test_praca_vigente_pelas_datas():
    agora = datetime(2026, 10, 1, tzinfo=n.FUSO)
    b = LoteBruto(id_externo="1", data_praca1="01/09/2026 10h", valor_praca1="R$ 1.150.000,00",
                  data_praca2="29/10/2026 10h", valor_praca2="R$ 689.000,00")
    lote = n.normalizar(b, agora=agora)
    assert lote.praca_atual == 2
    assert lote.lance_minimo == Decimal("689000.00")


def test_coordenada_fora_do_brasil_descartada():
    lote = n.normalizar(LoteBruto(id_externo="1", lat=48.85, lon=2.35))
    assert lote.lat is None and lote.lon is None


def test_debitos_so_afirma_o_que_a_fonte_diz():
    assert n.debitos_por_conta(None, "Apartamento com 2 quartos.") == "nao_informado"
    assert n.debitos_por_conta(None, "Débitos de IPTU e condomínio por conta do arrematante.") == "arrematante"
    assert n.debitos_por_conta(None, "Os débitos de condomínio e IPTU até a data do leilão são de responsabilidade do vendedor.") == "vendedor"
    assert n.debitos_por_conta(None, "Débitos tributários sub-rogam-se no preço, nos termos do art. 130 do CTN.") == "vendedor"
    # uma dívida com cada lado: vale a mais cautelosa
    assert n.debitos_por_conta(None, "IPTU por conta do comitente. Condomínio por conta do arrematante.") == "arrematante"
    assert n.debitos_por_conta("arrematante") == "arrematante"


def test_parcelamento():
    assert n.aceita_parcelamento(None, "Imóvel residencial.") is None
    assert n.aceita_parcelamento(None, "Admite-se proposta de pagamento parcelado, art. 895 do CPC.") is True
    assert n.aceita_parcelamento(None, "Pagamento em até 30 parcelas.") is True
    assert n.aceita_parcelamento(None, "Não aceita parcelamento. Pagamento somente à vista.") is False
    assert n.aceita_parcelamento("Sim") is True


def test_normalizar_preenche_debitos_e_parcelamento():
    b = LoteBruto(id_externo="1", descricao="Condomínio por conta do arrematante. Aceita parcelamento em até 12 vezes.")
    lote = n.normalizar(b)
    assert lote.debitos_por_conta == "arrematante"
    assert lote.aceita_parcelamento is True


def test_divida_nao_vira_avaliacao():
    from decimal import Decimal

    from coletor.normalizar import avaliacao_conferida

    texto = ("Dívida junto à credora fiduciária CEF R$ 187.226,40, não constituindo base de avaliação ou lance inicial. "
             "Avaliação: R$ 14.067,72 (quatorze mil).")
    assert avaliacao_conferida(Decimal("187226.40"), texto) == Decimal("14067.72")
    assert avaliacao_conferida(Decimal("14067.72"), texto) == Decimal("14067.72")
    assert avaliacao_conferida(Decimal("187226.40"), "Débito: R$ 187.226,40.") is None
    assert avaliacao_conferida(Decimal("500000.00"), "Casa avaliada. Débitos de IPTU R$ 1.200,00.") == Decimal("500000.00")


def test_nomes_de_lugar_e_comitentes_sujos():
    from coletor.normalizar import comitente, nome_lugar

    assert nome_lugar("RIO DE JANEIRO") == "Rio de Janeiro"
    assert nome_lugar("Portao Do Rosa") == "Portao do Rosa"
    assert comitente(".") is None
    assert comitente("Tjms") == "Tribunal de Justiça de Mato Grosso do Sul"
    assert comitente("Tribunal de Justiça de São Paulo Tjsp") == "Tribunal de Justiça de São Paulo"
    assert comitente("Sao Paulo Tribunal de Justica") == "Tribunal de Justiça de São Paulo"
    assert comitente("Parana Tribunal de Justica do Estado") == "Tribunal de Justiça do Paraná"


class _Cur:
    def __init__(self, linhas):
        self.linhas, self.trocas, self.rowcount = linhas, [], 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        if sql.startswith("update"):
            self.trocas.append(params)

    def fetchall(self):
        return self.linhas


def test_padronizar_cidades_escolhe_a_grafia_acentuada():
    from coletor.cli import padronizar_cidades

    cur = _Cur([{"uf": "SP", "cidade": c, "n": n} for c, n in [("Sao Paulo", 90), ("SÃO PAULO", 5), ("São Paulo", 3)]])
    banco = type("B", (), {"cursor": lambda self: cur, "commit": lambda self: None})()
    padronizar_cidades(banco)
    assert cur.trocas == [("São Paulo", "SP", ["Sao Paulo", "SÃO PAULO"])]
