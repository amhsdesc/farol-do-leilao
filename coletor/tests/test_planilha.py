"""Fontes que só oferecem planilha de exportação (Santander Imóveis): leitura do .xlsx baixado à mão."""
from decimal import Decimal

import pytest

from coletor.adaptadores import ErroDeFonte, Planilha
from coletor.http import Cliente
from coletor.normalizar import normalizar
from coletor.registro import carregar

openpyxl = pytest.importorskip("openpyxl")

LINHAS = [
    ("Código", "Matrícula", "Logradouro", "Área", "Preço", "Deságio"),
    ("02.26858", "11.917", "Rua José Ambrósio S/N - Centro - Santo Afonso/MT - Santo Afonso/MT", "372.68 m² de área terreno", "R$\xa017.500,00", "-23%"),
    ("02.24533", "20.656", "RUA BOM JARDIM S/N CASA 3 DO CONDOMINIO RESIDENCIAL PEREIRA - RENASCER- PHOC II - Camaçari/BA - Camaçari/BA",
     "38.25 m² de área construída", "R$\xa022.464,00", "-53%"),
    ("02.11111", "5.001", "Av. Brasil 100 apto 12 - Centro - Goiânia/GO", "54.1 m² de área privativa", "R$\xa01.250.000,00", "-"),
    ("02.22222", "", "Quadra 5 Lote 7 - Planaltina/DF - Planaltina/DF", "-", "R$\xa099.000,00", "-6%"),
]


def _planilha(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Imóveis"
    for linha in LINHAS:
        ws.append(linha)
    arq = tmp_path / "imoveis.xlsx"
    wb.save(arq)
    return arq


def test_santander_le_a_planilha_exportada_do_site(tmp_path):
    fonte = {**carregar()["santander-imoveis"], "arquivo": str(_planilha(tmp_path))}
    assert fonte["tipo"] == "planilha" and fonte["coleta"] == "manual"
    adaptador = Planilha(fonte, Cliente(intervalo=0))
    lotes = list(adaptador.coletar())
    assert [l.id_externo for l in lotes] == ["02.26858", "02.24533", "02.11111", "02.22222"]
    a, b, c, d = (normalizar(l, adaptador.padroes) for l in lotes)
    assert (a.uf, a.cidade, a.matricula) == ("MT", "Santo Afonso", "11.917")
    assert a.endereco == "Rua José Ambrósio S/N - Centro"          # cidade/UF repetidos no fim saem do endereço
    assert a.lance_minimo == Decimal("17500.00") and a.area_terreno == Decimal("372.68")
    assert (b.uf, b.cidade) == ("BA", "Camaçari") and b.area_total == Decimal("38.25")
    assert c.lance_minimo == Decimal("1250000.00") and c.area_privativa == Decimal("54.10") and c.uf == "GO"
    assert d.uf == "DF" and d.area_total is None and d.area_privativa is None
    assert (a.titulo, a.tipo) == ("Rua José Ambrósio S/N - Centro", "outros") and b.tipo == "casa"
    assert a.comitente == "Santander" and a.url == "https://www.santanderimoveis.com.br/buscar-imoveis?aba=1"


def test_planilha_sem_arquivo_ou_inexistente_da_erro_claro(tmp_path):
    fonte = carregar()["santander-imoveis"]
    with pytest.raises(ErroDeFonte, match="--arquivo"):
        list(Planilha(fonte, Cliente(intervalo=0)).coletar())
    with pytest.raises(ErroDeFonte, match="não encontrada"):
        list(Planilha({**fonte, "arquivo": str(tmp_path / "nao-existe.xlsx")}, Cliente(intervalo=0)).coletar())
