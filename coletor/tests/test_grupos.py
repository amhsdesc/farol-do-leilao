from coletor.grupos import montar_grupos


def test_todas_as_fontes_uma_vez_e_a_lenta_sozinha():
    ids = [f"f{i}" for i in range(20)]
    g = montar_grupos(ids, {i: 60.0 for i in ids} | {"f3": 2400.0})
    assert sorted(x for grupo in g for x in grupo) == sorted(ids)
    assert len(g) == 4 and g[0] == ["f3"]


def test_sem_historico_distribui_por_quantidade_com_teto():
    g = montar_grupos([f"f{i:02}" for i in range(23)], {})
    assert len(g) == 5 and max(map(len, g)) <= 5
    assert montar_grupos([], {}) == []


def test_teto_por_grupo():
    ids = [f"f{i}" for i in range(30)]
    g = montar_grupos(ids, {i: 1.0 for i in ids} | {"f0": 1000.0})
    assert max(map(len, g)) <= 12 and sum(map(len, g)) == 30
