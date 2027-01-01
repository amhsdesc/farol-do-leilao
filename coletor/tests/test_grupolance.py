def _grupolance(nome, url):
    from pathlib import Path
    from coletor.adaptadores.estruturado import ler_com_motivo
    return ler_com_motivo((Path(__file__).parent / "fixtures" / nome).read_text(encoding="utf-8"), "", url)


def test_grupolance_duas_pracas():
    r, motivo = _grupolance("grupolance_duas_pracas.html", "https://www.grupolance.com.br/pb/lucena/imoveis/terrenos-e-lotes/x-29170")
    assert r, motivo
    assert (r["cidade"], r["uf"], r["modalidade"], r["area_total"]) == ("Lucena", "PB", "judicial", "126050")
    assert (r["valor_praca1"], r["data_praca1"]) == (1890000.0, "2026-12-11T08:00")
    assert (r["valor_praca2"], r["data_praca2"], r["lance_minimo"]) == (945000.0, "2027-01-11T08:00", 945000.0)
    assert r["valor_avaliacao"] == 1890000.0 and r["processo"] == "0000000-00.2000.8.00.0000"
    assert r["edital_url"].startswith("https://cdn.grupolance.com.br/") and r["fotos"] and "id_externo" not in r


def test_grupolance_praca_unica_em_breve():
    r, motivo = _grupolance("grupolance_praca_unica.html", "https://www.grupolance.com.br/pr/irati/imoveis/terrenos-e-lotes/x-28028")
    assert r, motivo
    assert (r["cidade"], r["uf"], r["valor_praca1"], r["data_praca1"]) == ("Irati", "PR", 9400000.0, "2027-01-02T10:00")
    assert "valor_praca2" not in r and r["status"] == "aberto"
