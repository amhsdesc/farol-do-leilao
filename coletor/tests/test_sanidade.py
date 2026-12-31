"""Valores que a fonte preenche errado e que o normalizar não deixa chegar ao site."""
from datetime import datetime
from decimal import Decimal as D

from coletor.modelos import LoteBruto
from coletor.normalizar import cidade_plausivel, lote_de_teste, normalizar

AGORA = datetime(2026, 12, 31, 12, 0)


def lote(**kw):
    base = dict(id_externo="1", url="https://x", titulo="Casa 100m² em Brasília/DF")
    base.update(kw)
    return normalizar(LoteBruto(**base), agora=AGORA.astimezone())


def test_lance_de_um_centavo_nao_e_preco():
    assert lote(lance_minimo="0,01").lance_minimo is None
    assert lote(lance_minimo="1.500,00").lance_minimo == D("1500")


def test_area_de_um_centesimo_nao_e_area():
    assert lote(area_privativa="0,01").area_privativa is None
    assert lote(area_privativa="42,5").area_privativa == D("42.5")


def test_area_total_absurda_perto_da_privativa_e_descartada():
    r = lote(area_privativa="108,45", area_total="6,4")
    assert r.area_privativa == D("108.45") and r.area_total is None
    assert lote(area_privativa="61,93", area_total="51,58").area_total == D("51.58")  # a Caixa publica assim: vale o que ela diz


def test_data_fora_de_epoca_e_segunda_antes_da_primeira():
    assert lote(data_praca1="10/10/2040").data_praca1 is None
    r = lote(data_praca1="06/01/2027 10:00", data_praca2="13/01/2026 10:00")
    assert r.data_praca1 is not None and r.data_praca2 is None


def test_cidade_plausivel():
    assert cidade_plausivel("Belo Horizonte") == "Belo Horizonte"
    for lixo in ("Trt3 Vara do Trabalho de Ubá", "Matricula 12.898 CRI TIROS", "Lá", "Área 28.886 m² Florianópolis",
                 "LONDRINA | 1ª VARA DE EXECUÇÕES FISCAIS DE LONDRINA"):
        assert cidade_plausivel(lixo) is None
    assert lote(cidade="Matricula 12.898 CRI TIROS", uf="MG", titulo="Terreno em Tiros/MG").cidade == "Tiros"


def test_lote_de_teste():
    assert lote_de_teste("comitente para teste")
    assert not lote_de_teste("Casa em Testemunha/SP, ótimo estado")
