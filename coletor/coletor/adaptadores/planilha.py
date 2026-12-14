"""Adaptador para fontes que só oferecem uma planilha de exportação (xlsx ou csv) baixada à mão.

Serve a sites que protegem a API contra robôs mas oferecem ao visitante um botão "Exportar planilha"
(ex.: Santander Imóveis). A pessoa baixa a planilha no próprio navegador e a coleta lê o arquivo:
    python -m coletor coletar santander-imoveis --arquivo ~/Downloads/imoveis.xlsx

Configuração:
    tipo: planilha
    coleta: manual                    # fora da coleta automática (GitHub e local): só roda quando alguém informa o arquivo
    planilha:
      arquivo: ~/Downloads/imoveis.xlsx   # opcional: `--arquivo` na linha de comando tem prioridade
      aba: Imóveis                    # opcional (padrão: primeira aba)
      campos:                         # coluna da planilha -> campo; mesma mini-linguagem de extracao.py (`col`)
        id_externo: {col: Código}
        lance_minimo: {col: Preço}
    url_lote: "https://www.site.com.br/imovel/{id_externo}"   # opcional

Como é uma foto de um instante, a regra normal vale: lote que sumiu só vira `removido` se a planilha trouxer
pelo menos 50% dos ativos da fonte.
"""
from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Any, Iterator

from ..modelos import LoteBruto
from .base import Adaptador, ErroDeFonte

_AREA = re.compile(r"^\s*([\d.,]+)\s*m²\s*de\s*área\s*(\w+)", re.I)
_CIDADE_UF = re.compile(r"-\s*([^-/]+?)\s*/\s*([A-Z]{2})\s*$")


def _ler_linhas(caminho: Path, aba: str | None) -> list[dict[str, Any]]:
    if caminho.suffix.lower() in (".csv", ".txt"):
        with open(caminho, encoding="utf-8-sig", newline="") as f:
            amostra = f.read(4096)
            f.seek(0)
            sep = ";" if amostra.count(";") > amostra.count(",") else ","
            return list(csv.DictReader(f, delimiter=sep))
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise ErroDeFonte("Para ler .xlsx instale o openpyxl: pip install openpyxl") from e
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    ws = wb[aba] if aba else wb.worksheets[0]
    linhas = ws.iter_rows(values_only=True)
    cab = [str(c).strip() if c is not None else "" for c in next(linhas)]
    return [dict(zip(cab, r)) for r in linhas if any(c not in (None, "") for c in r)]


def _texto(v: Any) -> str:
    return str(v).replace("\xa0", " ").strip() if v is not None else ""


def _numero(v: Any) -> float | None:
    s = _texto(v)
    if not s or s == "-":
        return None
    return float(s.replace(".", "").replace(",", ".")) if "," in s else float(s)


class Planilha(Adaptador):
    tipo = "planilha"

    def coletar(self) -> Iterator[LoteBruto]:
        cfg = self.fonte.get("planilha") or {}
        arquivo = self.fonte.get("arquivo") or os.getenv("FAROL_PLANILHA_" + re.sub(r"\W", "_", self.fonte["id"]).upper()) \
            or cfg.get("arquivo")
        if not arquivo:
            raise ErroDeFonte(f"Informe a planilha: python -m coletor coletar {self.fonte['id']} --arquivo CAMINHO.xlsx")
        caminho = Path(str(arquivo)).expanduser()
        if not caminho.is_file():
            raise ErroDeFonte(f"Planilha não encontrada: {caminho}")
        linhas = _ler_linhas(caminho, cfg.get("aba"))
        if not linhas:
            raise ErroDeFonte("A planilha está vazia.")
        vistos: set[str] = set()
        for linha in linhas:
            campos = {k: self._valor(spec, linha) for k, spec in (cfg.get("campos") or {}).items()}
            campos = {k: v for k, v in campos.items() if v not in (None, "")}
            self._derivados(campos, linha)
            if self.fonte.get("url_lote") and campos.get("id_externo"):
                campos.setdefault("url", self.fonte["url_lote"].format(id_externo=campos["id_externo"]))
            lote = self.montar(campos)
            if lote and lote.id_externo not in vistos:
                vistos.add(lote.id_externo)
                yield lote

    @staticmethod
    def _valor(spec: Any, linha: dict[str, Any]) -> Any:
        col = spec["col"] if isinstance(spec, dict) else spec
        bruto = linha.get(col)
        v = _texto(bruto) if not isinstance(bruto, (int, float)) else bruto
        if isinstance(spec, dict) and spec.get("regex") and isinstance(v, str):
            m = re.search(spec["regex"], v)
            v = (m.group(1) if m and m.groups() else m.group(0)) if m else None
        return v

    @staticmethod
    def _derivados(campos: dict[str, Any], linha: dict[str, Any]) -> None:
        """Regras comuns às planilhas de bancos: cidade/UF no fim do endereço e tipo da área ('de área terreno')."""
        end = _texto(campos.get("endereco"))
        m = _CIDADE_UF.search(end)
        if m:
            campos.setdefault("cidade", m.group(1))
            campos.setdefault("uf", m.group(2))
            resto = end[: m.start()].rstrip(" -")
            repetido = _CIDADE_UF.search(resto)  # o site repete "- Cidade/UF" duas vezes
            if repetido and repetido.group(1) == m.group(1) and repetido.group(2) == m.group(2):
                resto = resto[: repetido.start()].rstrip(" -")
            campos["endereco"] = resto or end
            campos.setdefault("titulo", campos["endereco"])
        a = _AREA.match(_texto(campos.pop("area_texto", "")))
        if a:
            valor = _numero(a.group(1))
            tipo = a.group(2).lower()
            destino = {"terreno": "area_terreno", "privativa": "area_privativa", "construída": "area_total",
                       "construida": "area_total"}.get(tipo)
            if destino and valor:
                campos[destino] = valor
        desc = _numero(_texto(campos.get("desconto_banco_pct")).replace("%", "")) if campos.get("desconto_banco_pct") else None
        if desc is not None:
            campos["desconto_banco_pct"] = abs(desc)
        elif "desconto_banco_pct" in campos:
            campos.pop("desconto_banco_pct")
