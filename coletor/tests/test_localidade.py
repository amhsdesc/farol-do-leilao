from coletor.localidade import localidades_do_titulo, variantes_bairro, via_e_numero


def test_variantes_de_bairro():
    assert variantes_bairro("Setor Meireles (Santa Maria)") == ["Setor Meireles", "Santa Maria"]
    assert variantes_bairro("Jd N Sra Auxiliadora") == ["Jardim Nossa Senhora Auxiliadora"]
    assert variantes_bairro("Parque da Barragem Setor 11") == ["Parque da Barragem"]
    assert variantes_bairro("Vila Divineia Set A") == ["Vila Divineia"]
    assert variantes_bairro("Loteamento Chacara das Flores") == ["Loteamento Chacara das Flores", "Chacara das Flores"]
    assert variantes_bairro("Freguesia (Jacarepagua)") == ["Freguesia", "Jacarepagua"]


def test_nomes_genericos_nao_localizam():
    for b in ("Centro", "<UNKNOWN>", "", None, "Zona Rural"):
        assert variantes_bairro(b) == []


def test_via_e_numero():
    assert via_e_numero("RUA ARTHUR NAPOLEAO, N. 602, Bom Retiro") == ("Rua Arthur Napoleao", "602")
    assert via_e_numero("R ALUIZIO JOSE DE ARAUJO, N. 308, QDB LT27") == ("Rua Aluizio Jose De Araujo", "308")
    assert via_e_numero("AVENIDA MONUMENTAL, N. SN") == ("Avenida Monumental", None)
    assert via_e_numero("RUA X, N. 0, LT 1") == ("Rua X", None)
    assert via_e_numero("QUADRA QR 412, N. SN, Apto 1107") == (None, None)
    assert via_e_numero(None) == (None, None)


def test_lugar_no_titulo():
    assert localidades_do_titulo("Leilão Judicial: Casa 144m² em Ceilândia Norte - DF", "Brasilia", "DF") == ["Ceilândia Norte"]
    assert localidades_do_titulo("Loja Desocupada com 74,6m² total em Gama/DF", "Brasilia", "DF") == ["Gama"]
    assert localidades_do_titulo("Sala comercial, SRT/NORTE, Ed. Brasília Radio Center, Sala 2035, Asa Norte, Brasília/DF", "Brasília", "DF") == ["Asa Norte"]
    assert localidades_do_titulo("Vaga de garagem 12m² em Brasília/DF", "Brasília", "DF") == []   # é a própria cidade
    assert localidades_do_titulo("Casa em Gramado/RS", "Gramado", "RS") == []
