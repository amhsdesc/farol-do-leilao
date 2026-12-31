from pathlib import Path

from coletor.amostrar import analisar_html, comparar

FIX = Path(__file__).parent / "fixtures"


def test_analisa_pagina_da_caixa():
    an = analisar_html((FIX / "caixa_detalhe_sfi.html").read_text(encoding="utf-8", errors="ignore"))
    assert an["avaliacao"] and "250.000,00" in an["avaliacao"][0]
    rotulos = " ".join(r for r, _ in an["edital_links"]).lower()
    assert "edital" in rotulos and "matrícula" in rotulos


def test_foto_e_json_embutido():
    html = ('<html><head><meta property="og:image" content="https://x.com/f/1.jpg"></head><body>'
            '<img src="/logo.png"><img src="/f/2.webp"><p>Área de 45,5 m² — 1ª praça 10/01/2027 às 14:00</p>'
            '<a href="/docs/edital.pdf">Baixar edital</a>'
            '<script id="__NEXT_DATA__" type="application/json">{"props":{"lote":{"valorAvaliacao":1,"fotos":[]}}}</script></body></html>')
    an = analisar_html(html)
    assert an["fotos"] == 2  # logo não conta
    assert an["area"] and an["datas"] and an["edital_links"]
    assert {"valorAvaliacao", "fotos"} <= set(an["chaves_json"])


def test_comparar_so_aponta_o_que_falta_no_banco():
    an = {"avaliacao": ["Avaliação R$ 10,00"], "fotos": 3, "datas": [], "edital_links": [("edital", "/a.pdf")], "area": ["10 m²"]}
    lote = {"valor_avaliacao": None, "fotos": [], "edital_url": None, "area": 10}
    campos = [c for c, _ in comparar(lote, an)]
    assert campos == ["valor_avaliacao", "fotos", "edital_url"]
