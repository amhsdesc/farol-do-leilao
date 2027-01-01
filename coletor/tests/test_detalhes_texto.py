from decimal import Decimal

from coletor.detalhes_texto import detalhes_do_texto as dt
from coletor.modelos import LoteBruto
from coletor.normalizar import normalizar


def test_matricula_areas_e_avaliacao():
    r = dt("Casa em Condomínio", "<p>Área(s): 337,77 m2 de área de terreno, 58,82 m2 de área privativa.</p>"
           "<b>MATRÍCULA Nº 64.018</b> do 2º Ofício. Avaliação: R$ 450.000,00")
    assert r == {"matricula": "64.018", "area_terreno": Decimal("337.77"), "area_privativa": Decimal("58.82"),
                 "valor_avaliacao": Decimal("450000.00")}


def test_formas_curtas_dos_leiloes_judiciais():
    r = dt("Casa c/ 69,98m² - terreno c/ 140m²", "Imóvel matriculado sob o nº 8.947 no CRI.")
    assert r == {"matricula": "8.947", "area_terreno": Decimal("140.00")}


def test_na_duvida_fica_em_branco():
    assert "matricula" not in dt("", "Matrículas nº 101.609 e 101.610")
    assert "matricula" not in dt("", "Matrícula 20.118. Vaga: matrícula 20.119.")
    assert dt("COMBO: 2 IMÓVEIS", "Matrícula 20.118, área total de 302,40m²") == {}
    assert "area_terreno" not in dt("", "terreno com 300m2 e terreno com 450m2")
    assert "area_total" not in dt("", "fração ideal de 4 hectares, área total de 174m2")
    assert "area_total" not in dt("", "área total: 101,10 m² de área construída")
    assert "area_total" not in dt("", "95,79m² de área total privativa")


def test_so_vale_na_fonte_que_liga_e_nao_troca_o_que_a_fonte_disse():
    bruto = LoteBruto(id_externo="1", titulo="Casa", descricao="Matrícula nº 1.234. Avaliação: R$ 200.000,00",
                      matricula="999", lance_minimo="100000")
    assert normalizar(bruto, {"detalhes_do_texto": True}).matricula == "999"
    assert normalizar(bruto, {"detalhes_do_texto": True}).valor_avaliacao == Decimal("200000.00")
    assert normalizar(bruto, {}).valor_avaliacao is None


def test_avaliacao_fora_de_proporcao_com_o_lance_e_ignorada():
    bruto = LoteBruto(id_externo="1", titulo="Casa", descricao="Avaliação: R$ 5.000,00", lance_minimo="100000")
    assert normalizar(bruto, {"detalhes_do_texto": True}).valor_avaliacao is None
