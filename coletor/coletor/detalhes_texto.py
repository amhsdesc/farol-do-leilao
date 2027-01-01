"""Matrícula, áreas e avaliação escritas no texto do lote, sem IA.

Ligado por fonte com `detalhes_do_texto: true` no YAML. Só preenche o que a fonte não trouxe em campo próprio, e na
dúvida deixa em branco: dois valores diferentes para o mesmo campo, lote com mais de um imóvel ou fração de área
maior não geram nada.
"""
from __future__ import annotations

import html
import re
from typing import Any

_TAG = re.compile(r"<[^>]+>")
_M2 = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*(?:m2|metros quadrados)"
_LIGA = r"\s*(?:real |aproximada |aprox\.? )?(?:de |:\s*|com |c/ ?)?(?:aprox\.? |aproximadamente )?"

_AREAS = {
    "area_privativa": [_M2 + r"\s*de area (?:real )?privativa", r"area (?:real )?privativa" + _LIGA + _M2],
    "area_total": [_M2 + r"\s*de area total(?! (?:de |do )?(?:terreno|constru|edific|privativa))",
                   r"area total(?! (?:de |do )?(?:terreno|constru|edific))" + _LIGA + _M2 + r"(?!\s*de (?:area )?(?:constru|terreno))"],
    "area_terreno": [_M2 + r"\s*de area (?:total )?(?:de |do )terreno", _M2 + r"\s*de terreno",
                     r"area (?:total )?(?:de |do )terreno" + _LIGA + _M2,
                     r"(?<!ideal do )(?<!ideal de )\bterreno\s*(?:com |c/ ?|de )?(?:a |uma )?(?:area (?:total )?(?:de )?)?"
                     r"(?:aprox\.? |aproximadamente )?" + _M2],
}
# fração de um terreno maior: a área citada não é a do imóvel
_FRACAO = re.compile(r"area maior|fracao ideal de|parte ideal|\bhectares?\b|\d\s*ha\b")
_VARIOS = re.compile(r"\bcombo\b|\blote 0?2\b.*\bmatricula\b|\b[2-9] imoveis\b|\bdois imoveis\b")

_MATRICULA = re.compile(
    r"matricula(?:s|\(s\))?(?:\s+imobiliaria)?(?:\s+sob)?(?:\s+o)?(?:\s*n(?:o|\.o?|º|°)\.?)?\s*[:\-]?\s*(\d[\d.]*\d)"
    r"|matriculad[oa]\s+sob\s+(?:o\s+)?(?:n(?:o|\.o?|º|°)\.?\s*)?(\d[\d.]*\d)"
)
# "matrículas 101.609 e 101.610": mais de um número na mesma frase
_MATRICULA_LISTA = re.compile(r"matricula(?:s|\(s\))?[^.;]{0,20}?\d[\d.]*\d\s*(?:,|/| e )\s*\d[\d.]{2,}\d")


def _texto(*partes: Any) -> str:
    from .normalizar import simplificar  # aqui para não criar ciclo de importação
    t = " ".join(str(p) for p in partes if p)
    t = html.unescape(_TAG.sub(" ", t)).replace("²", "2").replace("\xa0", " ")
    return simplificar(t)


def _matricula(t: str) -> str | None:
    if _MATRICULA_LISTA.search(t):
        return None
    achadas: dict[str, str] = {}
    for m in _MATRICULA.finditer(t):
        n = (m.group(1) or m.group(2)).rstrip(".")
        digitos = n.replace(".", "").lstrip("0")
        if 3 <= len(digitos) <= 7:
            achadas[digitos] = n
    return next(iter(achadas.values())) if len(achadas) == 1 else None


def detalhes_do_texto(titulo: str | None, descricao: str | None) -> dict[str, Any]:
    from .normalizar import _ROTULO_AVALIACAO, _ROTULO_DIVIDA, area, dinheiro
    t = _texto(titulo, descricao)
    if not t or _VARIOS.search(t):
        return {}
    out: dict[str, Any] = {}
    if mat := _matricula(t):
        out["matricula"] = mat
    if not _FRACAO.search(t):
        for campo, padroes in _AREAS.items():
            valores = {v for p in padroes for m in re.finditer(p, t) if (v := area(m.group(1)))}
            if len(valores) == 1:
                out[campo] = valores.pop()
    avaliacoes = {dinheiro(m) for m in _ROTULO_AVALIACAO.findall(t)}
    avaliacoes -= {dinheiro(m) for m in _ROTULO_DIVIDA.findall(t)}
    if len(avaliacoes) == 1 and (v := avaliacoes.pop()):
        out["valor_avaliacao"] = v
    return out
