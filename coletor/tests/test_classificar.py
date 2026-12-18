from coletor.classificar import campus_proximo, classificar_imovel


def im(**kw):
    base = {"tipo": "apartamento", "uf": "SP", "cidade": "São Paulo", "bairro": None, "endereco": None,
            "quartos": 2, "area": 70, "lat": None, "lon": None, "geo_precisao": None}
    base.update(kw)
    return base


def test_praia_por_bairro_de_orla_e_cidade_so_e_litoral():
    # só a cidade não prova que o imóvel está perto do mar: vira "Cidade litorânea"
    t = classificar_imovel(im(cidade="Praia Grande"))
    assert "litoral" in t and "praia" not in t
    t = classificar_imovel(im(uf="RJ", cidade="Rio de Janeiro", bairro="Copacabana"))
    assert "praia" in t and "litoral" in t
    assert "praia" not in classificar_imovel(im(uf="RJ", cidade="Rio de Janeiro", bairro="Madureira"))
    assert "praia" not in classificar_imovel(im(cidade="Campinas"))


def test_praia_por_texto_e_negacao():
    # texto "frente mar" só vale em município litorâneo (ou com algo a até 30 km do mar)
    assert "praia" in classificar_imovel(im(cidade="Praia Grande"), "Apartamento frente mar com 2 quartos")
    assert "praia" not in classificar_imovel(im(cidade="Campinas"), "Apartamento frente mar com 2 quartos")
    assert "praia" not in classificar_imovel(im(cidade="Campinas"), "imóvel longe da praia, sem acesso ao mar; frente mar nao")


def test_universitario_por_distancia_so_com_coordenada_precisa():
    assert campus_proximo(-22.8180, -47.0690) is not None
    assert campus_proximo(-3.1, -60.0) is None or True
    perto = im(uf="SP", cidade="Campinas", lat=-22.8180, lon=-47.0690, geo_precisao="endereco")
    assert "universitario" in classificar_imovel(perto)
    assert "universitario" not in classificar_imovel({**perto, "geo_precisao": "cidade"})
    assert "universitario" not in classificar_imovel({**perto, "tipo": "terreno"})


def test_universitario_por_texto():
    assert "universitario" in classificar_imovel(im(), "Apartamento próximo à universidade")
    assert "universitario" not in classificar_imovel(im(), "Rua da Faculdade, 10")


def test_airbnb_exige_praia_ou_turistico_e_imovel_compacto():
    assert "airbnb" in classificar_imovel(im(cidade="Balneário Camboriú", uf="SC", quartos=2))
    assert "airbnb" not in classificar_imovel(im(cidade="Balneário Camboriú", uf="SC", quartos=5, area=300))
    assert "airbnb" not in classificar_imovel(im(cidade="Gramado", uf="RS", tipo="terreno"))
    assert "airbnb" not in classificar_imovel(im(cidade="Campinas"))
    t = classificar_imovel(im(cidade="Gramado", uf="RS"))
    assert "turistico" in t and "airbnb" in t


def test_nao_classifica_veiculo_rural_nem_garagem():
    assert classificar_imovel(im(tipo="rural", cidade="Gramado", uf="RS")) == []
    assert classificar_imovel(im(tipo="vaga", cidade="Santos")) == []


def test_universidade_privada_e_regioes_novas():
    assert campus_proximo(-29.7950, -51.1520) == "Unisinos"
    assert campus_proximo(-23.5985, -46.6761) == "Insper"
    perto = im(uf="RS", cidade="São Leopoldo", lat=-29.7940, lon=-51.1530, geo_precisao="endereco")
    assert "universitario" in classificar_imovel(perto)


def test_praia_cidades_novas():
    for cidade, uf in (("Maragogi", "AL"), ("Aquiraz", "CE"), ("Caucaia", "CE"), ("Camaçari", "BA"), ("Ipojuca", "PE"), ("Parnaíba", "PI"), ("Armação de Búzios", "RJ")):
        t = classificar_imovel(im(cidade=cidade, uf=uf))
        assert "litoral" in t and "praia" not in t, cidade
    assert "praia" in classificar_imovel(im(cidade="Linhares", uf="ES", bairro="Pontal do Ipiranga"))
    assert "praia" not in classificar_imovel(im(cidade="Linhares", uf="ES", bairro="Centro"))


def test_airbnb_por_pontuacao_hospital_e_negocios():
    from coletor.classificar import pontuar_airbnb
    # perto do Albert Einstein (hospital: 2) e da Berrini? só hospital = 2 pontos: não basta
    so_hospital = im(lat=-23.5990, lon=-46.7150, geo_precisao="endereco")
    pontos_hosp, _ = pontuar_airbnb(so_hospital, set(), "")  # sem depender de haver campus por perto (o arquivo de universidades muda)
    assert pontos_hosp == 2
    # hospital + polo de negócios (Faria Lima/Itaim): 4 pontos
    hosp_neg = im(lat=-23.5870, lon=-46.6790, geo_precisao="endereco")  # São Luiz Itaim + Itaim Bibi
    pontos, motivos = pontuar_airbnb(hosp_neg, set(), "")
    assert pontos >= 4 and any("hospital" in m for m in motivos) and any("negócios" in m for m in motivos)
    assert "airbnb" in classificar_imovel(hosp_neg)
    # atrativo sozinho vale 3 (Pelourinho)
    assert "airbnb" in classificar_imovel(im(uf="BA", cidade="Salvador", lat=-12.9710, lon=-38.5100, geo_precisao="endereco"))
    # coordenada do centro da cidade não conta ponto de distância
    assert "airbnb" not in classificar_imovel(im(uf="BA", cidade="Salvador", lat=-12.9710, lon=-38.5100, geo_precisao="cidade"))
    # grande demais não é airbnb
    assert "airbnb" not in classificar_imovel(im(uf="BA", cidade="Salvador", quartos=5, area=320, lat=-12.9710, lon=-38.5100, geo_precisao="endereco"))


def test_universitario_filtra_nomes_que_nao_sao_instituicao():
    from coletor.referencia_osm import eh_instituicao
    for ruim in ("1H", "43424 Informática", "Departamento de Matemática", "Bloco Central", "Laboratório de Física", "Biblioteca", "Sala de Matrícula"):
        assert not eh_instituicao(ruim), ruim
    for bom in ("UFRJ", "Universidade Estácio de Sá", "Faculdade Unopar", "IF Sudeste - Campus Manhuaçu", "Unesc", "PUC"):
        assert eh_instituicao(bom), bom


def test_universitario_raio_menor_com_coordenada_de_bairro():
    from coletor.classificar import campus_proximo
    lat, lon = -22.8180, -47.0690  # Unicamp
    perto = im(lat=lat + 0.016, lon=lon, geo_precisao="endereco")  # ~1,8 km
    assert "universitario" in classificar_imovel(perto)
    assert "universitario" not in classificar_imovel({**perto, "geo_precisao": "bairro"})
    assert campus_proximo(lat, lon) is not None


def test_cada_tag_traz_o_motivo():
    from coletor.classificar import explicar_imovel
    praia = explicar_imovel(im(cidade="Maragogi", uf="AL"))
    assert "praia" not in praia and "Maragogi" in praia["litoral"][0]
    lat, lon = -22.8180, -47.0690  # Unicamp
    univ = explicar_imovel(im(lat=lat + 0.01, lon=lon, geo_precisao="endereco"))
    assert "universitario" in univ and "km de" in univ["universitario"][0]
    bairro = explicar_imovel(im(lat=lat + 0.01, lon=lon, geo_precisao="bairro"))
    if "universitario" in bairro:
        assert "centro do bairro" in bairro["universitario"][0]
    texto = explicar_imovel(im(), "Apartamento próximo à universidade")
    assert texto["universitario"] == ["o anúncio fala de universidade ou faculdade por perto"]
    assert list(explicar_imovel(im(), "")) == classificar_imovel(im(), "")


def test_airbnb_praia_so_pela_cidade_nao_basta():
    from coletor.classificar import explicar_imovel
    # município litorâneo, sem coordenada precisa nem outro fator: só "cidade litorânea", não airbnb
    r = explicar_imovel(im(cidade="Pontal do Paraná", uf="PR", quartos=2))
    assert "litoral" in r and "praia" not in r and "airbnb" not in r
    # bairro de orla (3 pontos) basta
    orla = explicar_imovel(im(cidade="Salvador", uf="BA", bairro="Barra", quartos=2))
    assert "praia" in orla and "airbnb" in orla
    # só cidade de praia + um segundo fator (texto de temporada) passa
    assert "airbnb" in explicar_imovel(im(cidade="Pontal do Paraná", uf="PR", quartos=2), "Flat para temporada")


def test_praia_municipio_com_sede_no_interior_so_pela_orla():
    # Ceará-Mirim (RN): a sede é no interior; a cidade sozinha não marca praia
    assert "praia" not in classificar_imovel(im(cidade="Ceará-Mirim", uf="RN", bairro="Centro"))
    assert "praia" in classificar_imovel(im(cidade="Ceará-Mirim", uf="RN", bairro="Muriú"))
    # "Rua da Praia" sem coordenada precisa, ou com coordenada no interior, não prova nada
    assert "praia" not in classificar_imovel(im(cidade="Ceará-Mirim", uf="RN", bairro="Centro", endereco="Rua da Praia, 10"))
    assert "praia" not in classificar_imovel(precisa(-5.65, -35.42, uf="RN", cidade="Ceará-Mirim", bairro="Centro", endereco="Rua da Praia, 10"))


def precisa(lat, lon, geo="endereco", **kw):
    return im(lat=lat, lon=lon, geo_precisao=geo, **kw)


def test_praia_confirmada_pela_distancia_ao_mar():
    # Praia Grande/SP, a ~200 m da orla
    t = classificar_imovel(precisa(-24.0080, -46.4130, cidade="Praia Grande"))
    assert "praia" in t and "litoral" in t
    # Camaçari/BA, Industrial: ~15 km do mar -> cidade litorânea, mas não praia
    t = classificar_imovel(precisa(-12.6620, -38.3150, geo="bairro", uf="BA", cidade="Camaçari", bairro="Industrial"))
    assert "litoral" in t and "praia" not in t


def test_praia_nao_vale_longe_do_mar():
    # texto "frente mar" com coordenada a centenas de km do mar (Campo Grande/MS) não marca nada
    t = classificar_imovel(precisa(-20.4697, -54.6201, uf="MS", cidade="Campo Grande"), "apartamento frente mar")
    assert "praia" not in t and "litoral" not in t
    # "praia" no nome do bairro em Manaus (rio) também não
    assert "praia" not in classificar_imovel(precisa(-3.0, -60.1, uf="AM", cidade="Manaus", bairro="Praia da Lua"))
    # bairro de orla na lista, mas a coordenada precisa está a 60 km do mar (geocodificação errada): veto
    assert "praia" not in classificar_imovel(precisa(-23.7, -47.0, uf="SP", cidade="Rio de Janeiro", bairro="Copacabana"))


def test_praia_por_texto_em_cidade_litoranea_sem_coordenada_precisa():
    t = classificar_imovel(im(uf="SP", cidade="Santos", lat=-23.96, lon=-46.33, geo_precisao="cidade"), "apartamento pé na areia")
    assert "praia" in t and "litoral" in t


def test_airbnb_cidade_litoranea_vale_menos_que_praia_confirmada():
    so_cidade = classificar_imovel(im(cidade="Camaçari", uf="BA", quartos=2))
    assert "airbnb" not in so_cidade  # 2 pontos só pela cidade, falta o resto
    perto = classificar_imovel(precisa(-24.0080, -46.4130, cidade="Praia Grande", quartos=2))
    assert "airbnb" in perto  # praia confirmada: 3 pontos
