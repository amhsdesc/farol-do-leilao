from datetime import datetime, timedelta, timezone

import httpx
import pytest

from coletor.detalhe_pagina import LeitorDePagina, aplicar, extrair_campos
from coletor.modelos import LoteBruto

HTML = """<html><head><script type="application/ld+json">{"image": ["https://s/1.jpg", "https://s/2.jpg"]}</script></head>
<body><div id="d">Casa com terreno de 300,00 m². Imóvel ocupado. Proc. 1001238-56.2023.5.02.0323 e 1001238-56.2023.5.02.0323.</div>
<a class="ed" href="/e.pdf">Edital</a></body></html>"""

CAMPOS = {
    "area_terreno": {"css": "#d", "regex": r"terreno de ([\d.,]+)\s*m"},
    "ocupacao": {"css": "#d", "regex": r"(?i)(im[óo]vel\s+(?:des)?ocupado)"},
    "processo": {"texto_regex": r"(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})", "todos": True, "unico": True},
    "edital_url": {"css": "a.ed", "attr": "href"},
    "fotos": {"ld_json": "image"},
}


def test_extrair_campos_html():
    r = extrair_campos(HTML, "https://site.com/lote/1", {"campos": CAMPOS})
    assert r["area_terreno"] == "300,00"
    assert r["ocupacao"] == "Imóvel ocupado"
    assert r["processo"] == "1001238-56.2023.5.02.0323"
    assert r["edital_url"] == "https://site.com/e.pdf"
    assert r["fotos"] == ["https://s/1.jpg", "https://s/2.jpg"]


def test_processo_ambiguo_nao_e_lido():
    html = "<body>Proc 1001238-56.2023.5.02.0323 e 4021474-88.2026.8.26.0602</body>"
    assert "processo" not in extrair_campos(html, "https://s/", {"campos": {"processo": CAMPOS["processo"]}})


def test_json_em_atributo():
    html = '<div data-page=\'{"props": {"lot": {"street": "Rua A", "images": [{"name": "a.webp"}]}}}\'></div>'
    cfg = {"formato": "json_em_atributo", "attr": "data-page", "campos": {
        "endereco": {"json": "props.lot.street"},
        "fotos": {"json": "props.lot.images[*].name", "modelo_cada": "https://cdn/{}"}}}
    assert extrair_campos(html, "https://s/", cfg) == {"endereco": "Rua A", "fotos": ["https://cdn/a.webp"]}


def test_aplicar_so_preenche_vazio_e_nunca_a_identidade():
    b = LoteBruto(id_externo="1", url="https://s/1", cidade="Rio", area_total="10")
    feitos = aplicar(b, {"area_total": "99", "matricula": "123", "id_externo": "x", "url": "https://outra", "fotos": "https://f/1.jpg"})
    assert b.area_total == "10" and b.matricula == "123" and b.id_externo == "1" and b.url == "https://s/1"
    assert b.fotos == ["https://f/1.jpg"]
    assert sorted(feitos) == ["fotos", "matricula"]


class CacheFalso:
    def __init__(self, inicial=None):
        self.d = dict(inicial or {})

    def ler(self, chave):
        return self.d.get(chave)

    def gravar(self, chave, dados):
        self.d[chave] = (dados, datetime.now(timezone.utc))


class ClienteFalso:
    def __init__(self, resposta=None, erro=None):
        self.chamadas = []
        self.resposta, self.erro = resposta, erro

    def get(self, url, **kw):
        self.chamadas.append(url)
        if self.erro:
            raise self.erro
        return httpx.Response(200, text=self.resposta or HTML)


def _fonte(**extra):
    return {"id": "f", "detalhe_pagina": {"campos": CAMPOS, **extra}}


def _lote(n):
    return LoteBruto(id_externo=str(n), url=f"https://site.com/lote/{n}")


def test_leitor_le_grava_cache_e_reaproveita():
    cache, cli = CacheFalso(), ClienteFalso()
    leitor = LeitorDePagina(_fonte(), cli, cache)
    b = leitor.completar(_lote(1))
    assert b.matricula is None and b.area_terreno == "300,00" and b.processo
    leitor.completar(_lote(1))  # segunda vez: do cache
    assert len(cli.chamadas) == 1 and leitor.lidas == 1


def test_leitor_respeita_o_teto_por_execucao():
    cli = ClienteFalso()
    leitor = LeitorDePagina(_fonte(max_por_execucao=2), cli, CacheFalso())
    saida = list(leitor.envolver(_lote(n) for n in range(5)))
    assert len(cli.chamadas) == 2 and len(saida) == 5 and saida[4].area_terreno is None


def test_leitor_nao_le_se_o_lote_ja_tem_tudo():
    cli = ClienteFalso()
    b = LoteBruto(id_externo="1", url="https://s/1", area_terreno="1", ocupacao="x", processo="p", edital_url="e", fotos=["f"])
    LeitorDePagina(_fonte(), cli, CacheFalso()).completar(b)
    assert cli.chamadas == []


def test_falha_e_registrada_e_nao_repete_logo():
    cache, cli = CacheFalso(), ClienteFalso(erro=httpx.ConnectError("x"))
    leitor = LeitorDePagina(_fonte(), cli, cache)
    leitor.completar(_lote(1))
    leitor.completar(_lote(1))
    assert len(cli.chamadas) == 1 and leitor.falhas == 1


def test_falhas_seguidas_param_a_fonte():
    cli = ClienteFalso(erro=httpx.ConnectError("x"))
    leitor = LeitorDePagina(_fonte(), cli, CacheFalso())
    list(leitor.envolver(_lote(n) for n in range(20)))
    assert len(cli.chamadas) == 5 and leitor.parou


def test_cache_vencido_e_relido_e_falha_antiga_e_retentada():
    velho = datetime.now(timezone.utc) - timedelta(days=40)
    cache = CacheFalso({"pg:https://site.com/lote/1": ({"area_terreno": "1"}, velho),
                        "pg:https://site.com/lote/2": ({"falhou_em": "x"}, velho)})
    cli = ClienteFalso()
    leitor = LeitorDePagina(_fonte(), cli, cache)
    assert leitor.completar(_lote(1)).area_terreno == "300,00"
    leitor.completar(_lote(2))
    assert len(cli.chamadas) == 2


def test_campo_novo_no_yaml_faz_reler_paginas_ja_lidas():
    cache, cli = CacheFalso(), ClienteFalso()
    LeitorDePagina(_fonte(), cli, cache).completar(_lote(1))
    outra = {"id": "f", "detalhe_pagina": {"campos": {**CAMPOS, "matricula": {"texto_regex": r"matr[íi]cula (\\d+)"}}}}
    LeitorDePagina(outra, cli, cache).completar(_lote(1))
    assert len(cli.chamadas) == 2
    LeitorDePagina(outra, cli, cache).completar(_lote(1))  # mesma assinatura: do cache
    assert len(cli.chamadas) == 2
