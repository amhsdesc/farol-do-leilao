"""`amostrar-lote FONTE`: baixa poucas páginas de lote de uma fonte e diz o que a página mostra que o banco não tem.

Serve para separar "o site não informa" de "o site informa e nós não lemos". Não grava nada no banco.
Respeita robots.txt e o intervalo entre requisições; se o site recusar (403/429), para e avisa: não há contorno.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

DINHEIRO = r"R\$\s*\d[\d\.]*(?:,\d{2})?"
CNJ = r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}"
EXT_FOTO = re.compile(r"\.(?:jpe?g|png|webp)(?:\?|$)", re.I)
NAO_FOTO = re.compile(r"logo|icon|sprite|banner|favicon|avatar|loading|placeholder|whatsapp|facebook|selo", re.I)
CHAVE_JSON = re.compile(r"aval|edital|foto|image|imagem|photo|area|data|praca|leilao|lance|matricula|ocup|processo|financ|fgts", re.I)


def _chaves_json(obj, achadas: set[str], prof: int = 0) -> None:
    if prof > 6 or len(achadas) > 60:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if CHAVE_JSON.search(str(k)):
                achadas.add(str(k))
            _chaves_json(v, achadas, prof + 1)
    elif isinstance(obj, list):
        for v in obj[:5]:
            _chaves_json(v, achadas, prof + 1)


def analisar_html(html: str) -> dict:
    """O que a página mostra, por campo. Valores: contagem, trecho ou lista curta."""
    sopa = BeautifulSoup(html, "html.parser")
    scripts_json: list = []
    for s in sopa.find_all("script"):
        t = (s.string or s.get_text() or "").strip()
        if t[:1] in "{[" and (s.get("type") in (None, "", "application/json", "application/ld+json") or s.get("id") == "__NEXT_DATA__"):
            try:
                scripts_json.append(json.loads(t))
            except ValueError:
                pass
    chaves: set[str] = set()
    for obj in scripts_json:
        _chaves_json(obj, chaves)
    for s in sopa(["script", "style", "noscript"]):
        s.decompose()
    texto = re.sub(r"\s+", " ", sopa.get_text(" ")).strip()
    baixo = texto.lower()

    fotos = {i.get("src") or i.get("data-src") or "" for i in sopa.find_all("img")}
    fotos |= {m.get("content", "") for m in sopa.find_all("meta", attrs={"property": "og:image"})}
    fotos = {f for f in fotos if f and EXT_FOTO.search(f) and not NAO_FOTO.search(f)}

    edital = []
    for a in sopa.find_all("a"):
        rotulo = a.get_text(" ", strip=True)
        alvo = (a.get("href") or "") + " " + (a.get("onclick") or "") + " " + (a.get("data-url") or "")
        if re.search(r"edital|anexo|regulamento|matr[ií]cula|laudo", rotulo + " " + alvo, re.I) or ".pdf" in alvo.lower():
            edital.append((rotulo[:50], alvo.strip()[:140]))

    def achar(padrao: str, n: int = 2) -> list[str]:
        return [re.sub(r"\s+", " ", m.group(0))[:90] for m in list(re.finditer(padrao, texto, re.I))[:n]]

    return {
        "fotos": len(fotos),
        "avaliacao": achar(r"avalia[çc][ãa]o[^R]{0,30}" + DINHEIRO),
        "valores_em_reais": len(re.findall(DINHEIRO, texto)),
        "datas": achar(r"\d{2}/\d{2}/\d{4}(?:\s*(?:às|as|-)?\s*\d{1,2}[:h]\d{2})?", 3),
        "area": achar(r"\d[\d\.]*(?:,\d+)?\s*m[²2]", 3),
        "edital_links": edital[:5],
        "matricula": achar(r"matr[ií]cula[^.]{0,40}\d[\d\.]*"),
        "processo": achar(CNJ),
        "ocupacao": achar(r"\b(?:desocupad[oa]|ocupad[oa])\b", 2),
        "financiamento": achar(r"financiamento[^.]{0,40}", 1),
        "tamanho_texto": len(texto),
        "chaves_json": sorted(chaves)[:40],
    }


# campo do banco → o que olhar na análise da página
COMPARACOES = [
    ("valor_avaliacao", "avaliacao"), ("data_praca1", "datas"), ("fotos", "fotos"), ("area", "area"),
    ("edital_url", "edital_links"), ("matricula", "matricula"), ("processo", "processo"),
    ("ocupacao", "ocupacao"), ("aceita_financiamento", "financiamento"),
]


def comparar(lote: dict, analise: dict) -> list[tuple[str, str]]:
    """Campos que o banco não tem para este lote e que a página mostra: (campo, o que a página mostra)."""
    achados = []
    for campo, sinal in COMPARACOES:
        valor = lote.get(campo)
        vazio = valor in (None, "", [], "nao_informado") or (campo == "fotos" and not valor)
        na_pagina = analise.get(sinal)
        if vazio and na_pagina:
            achados.append((campo, str(na_pagina)[:110]))
    return achados


def salvar(pasta: Path, nome: str, html: str) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / nome
    arq.write_text(html, encoding="utf-8")
    return arq
