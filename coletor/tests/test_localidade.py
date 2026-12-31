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


from coletor.localidade import endereco_do_texto, extrair_local  # noqa: E402


def test_bairro_e_rua_no_titulo_de_cada_leiloeiro():
    # Mega Leilões: "... - Bairro - Cidade - UF"
    assert extrair_local("Casa 377 m² (privativa + comum) - Jardim Carioca - Rio de Janeiro - RJ", None, None, None, "Rio de Janeiro", "RJ")[0] == "Jardim Carioca"
    # Grupo Lance: título "... - Bairro - Cidade/UF" e "Endereço: Rua X, 270, Bairro, Cidade/UF" na descrição
    d = "Apartamento 121, área total de 232m². Endereço: Rua Tucuna, 270, Perdizes, São Paulo/SP, 05021-010."
    assert extrair_local("Apartamento 121 - Perdizes - São Paulo/SP", d, None, None, "São Paulo", "SP") == ("Perdizes", "Rua Tucuna, 270")
    # Biasi: o "endereço" é a frase inteira do anúncio
    frase = "Casa - Nova Rio Brilhante - Rio Brilhante/MS. Rua Teresinha Basso, 797, Nova Rio Brilhante, Rio Brilhante/MS. Lance mínimo R$ 188.849,35."
    assert extrair_local("Casa - Nova Rio Brilhante - Rio Brilhante/MS", None, frase, None, "Rio Brilhante", "MS") == ("Nova Rio Brilhante", "Rua Teresinha Basso, 797")
    # Santander: "RUA X 615 ... - BAIRRO" (o endereço já vem bom, só falta o bairro)
    e = "RUA ONZE 100 - SETOR BREJO DO PINTO II"
    assert extrair_local(e, None, e, None, "Brasília", "DF") == ("SETOR BREJO DO PINTO II", e)
    # Superbid: HTML da descrição
    d = "<p>Endereço Completo:<br>RUA PLATINA, Nº 3 VILA SÃO JOÃO CRIXÁS/GO<br><br>Características"
    assert extrair_local("Casa 360m² | DESOCUPADA | Vila São João/Crixás-GO", d, None, None, "Crixás", "GO") == ("Vila São João", "RUA PLATINA, 3")
    # "Bairro X" escrito na descrição
    d = "Terreno c/ 403m², situado na Rua Projetada, Bairro Araçá, Aurora/CE."
    assert extrair_local("Terreno c/ 403m² - Aurora/CE", d, None, None, "Aurora", "CE")[0] == "Araçá"


def test_nunca_troca_o_que_a_fonte_informou():
    assert extrair_local("Casa - Vila Nova - Gramado/RS", None, "Rua A, 10", "Centro Velho", "Gramado", "RS") == ("Centro Velho", "Rua A, 10")


def test_sem_certeza_devolve_nada():
    # "Centro" colado na cidade, só a cidade no título, quadra do DF: nada a extrair
    assert extrair_local("em leilão - Avenida Floriano Peixoto, 771 - Centro Novo do Maranhão/MA - Banco Bradesco S/A | Z38356", None, "Avenida Floriano Peixoto, 771", None, "Novo do Maranhão", "MA")[0] is None
    assert extrair_local("Terreno c/ 147m² - Liberdade/MG", None, None, None, "Liberdade", "MG") == (None, None)
    assert extrair_local("Apartamento", None, "QUADRA QR 412, N. SN, Apto 1107", None, "Brasília", "DF") == (None, "QUADRA QR 412, N. SN, Apto 1107")
    assert endereco_do_texto("Vaga de garagem 12m² em Brasília/DF", None) is None


def test_santander_com_numero_sem_virgula_vira_endereco():
    assert via_e_numero("RUA BRANCA MOGLIA TAVARES 640 - POPULAR") == ("Rua Branca Moglia Tavares", "640")
    assert via_e_numero("Rua Gentil de Ouro 615 Apto 107, Bloco 12, Jardins Campo Grande - INHOAIBA") == ("Rua Gentil De Ouro", "615")


def test_numero_com_ponto_de_milhar_e_rua_com_aspas():
    assert endereco_do_texto(None, "imóvel na Rua José Luiz, nº 1.200, Montenegro/RS") == "Rua José Luiz, 1200"
    assert endereco_do_texto(None, "situado na Rua “1” do loteamento") is None


def test_cidade_uf_do_texto():
    from coletor.localidade import cidade_uf_do_texto as f
    assert f("LOTE 013 - LOTE - Parte posterior da Praça José Lins do Rego, Timbaúba/PE, Área de 4.180,00m²") == ("Timbaúba", "PE")
    assert f("LOTE 072 - SALA COMERCIAL - Sala nº 409, Edifício Royalton Center, Avenida Prudente de Morais, nº 287, Santo Antônio, Belo Horizonte/MG, com área") == ("Belo Horizonte", "MG")
    assert f("LOTE 137 - TERRENO - Trevo, Cachoeiro de Itapemirim/ES, Área de 17.455,00m²") == ("Cachoeiro de Itapemirim", "ES")
    assert f("LOTE 084 - TERRENO COM BENFEITORIAS - Rua Dr. Augusto Dupart, 374, Rio Grande/RS, Área") == ("Rio Grande", "RS")
    assert f("Terreno Palmeira das Missões/RS") == ("Palmeira das Missões", "RS")
    assert f("Laje corporativa de 800 m² na Rua São Bento, 8, Sala 901, Centro/RJ – VENDA DIRETA") == (None, "RJ")
    assert f("Casa em Centro Novo do Maranhão/MA") == ("Centro Novo do Maranhão", "MA")
    assert f("Imóvel com 100 m²/ano, pague em 30 vezes") == (None, None)
    assert f("Apartamento sem cidade") == (None, None)
    assert f(None, "Lote em Sorocaba/SP") == ("Sorocaba", "SP")


def test_normalizar_usa_cidade_e_uf_do_titulo():
    from coletor.modelos import LoteBruto
    from coletor.normalizar import normalizar
    b = LoteBruto(id_externo="1", titulo="LOTE ÚNICO - Terreno de 719,60 m², Rua Santa Rosa, S/n — Vista Alegre, Palmeira das Missões/RS. Venda Direta.")
    n = normalizar(b, {"uf": "RJ"})  # RJ é o padrão da fonte no YAML; o título diz RS
    assert (n.cidade, n.uf) == ("Palmeira das Missões", "RS")
    b2 = LoteBruto(id_externo="2", titulo="LOTE 013 - LOTE - Praça José Lins do Rego, Timbaúba/PE, Área de 4.180,00m²")
    n2 = normalizar(b2, {})
    assert (n2.cidade, n2.uf) == ("Timbaúba", "PE")
    b3 = LoteBruto(id_externo="3", titulo="Casa em Sorocaba/SP", cidade="Campinas", uf="SP")
    assert normalizar(b3, {}).cidade == "Campinas"  # a cidade que a fonte deu não é trocada
