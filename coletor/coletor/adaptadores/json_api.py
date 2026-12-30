"""Adaptador para sites que carregam os lotes por uma API JSON (o jeito mais estável de coletar).

Use `python -m coletor inspecionar URL` para descobrir o endpoint: ele lista as respostas JSON
que a página baixa ao abrir.

Configuração:
    tipo: json_api
    requisicao:
      url: https://api.site.com.br/lotes
      metodo: GET                       # ou POST
      params: {pagina: "{pagina}", tamanho: 50, categoria: imoveis}
      corpo: {...}                      # para POST (aceita {pagina})
      cabecalhos: {...}
      pagina_inicial: 1
      paginas_max: 100
      tentativas: 3                     # por página, em erro 429/5xx; a espera dobra a cada uma (5 s, 10 s, 20 s...)
      passo: 10                         # só com {deslocamento} (offset): itens por página da API
      inertia: https://www.site.com.br/lista   # sites Laravel/Inertia: lê a versão na página e pede a lista em JSON
                                        # (cabeçalhos X-Inertia); a lista fica em props.<...>, use em `itens`
      abrir_pagina: https://www.site.com.br/   # só para APIs que recusam quem não é navegador: abre essa
                                        # página num Chromium (User-Agent identificado) e faz as chamadas de dentro dela
    itens: "dados.lotes"                # caminho até a lista de lotes na resposta
    campos:
      id_externo: {json: id}
      titulo: {json: titulo}
      lance_minimo: {json: "valores.lanceInicial"}
    url_lote: "https://www.site.com.br/lote/{id}"   # opcional: monta a URL do lote com campos do item
"""
from __future__ import annotations

import html
import json
import re
from typing import Any, Iterator

from ..modelos import LoteBruto
from .base import Adaptador, ErroDeFonte
from .extracao import Extrator, caminho_json


def _substituir(obj: Any, pagina: int, deslocamento: int = 0) -> Any:
    """{pagina} vira o número da página; {deslocamento} vira (página - inicial) x passo, para APIs que paginam por offset."""
    if isinstance(obj, str):
        if obj == "{pagina}":
            return int(pagina)
        if obj == "{deslocamento}":
            return int(deslocamento)
        return obj.replace("{pagina}", str(pagina)).replace("{deslocamento}", str(deslocamento))
    if isinstance(obj, dict):
        return {k: _substituir(v, pagina, deslocamento) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_substituir(v, pagina, deslocamento) for v in obj]
    return obj


def _url_modelo(modelo: str, item: Any) -> str:
    """'https://x/{endereco.estado}/{endereco.cidade|slug}/{id}' preenchido com caminhos do JSON do item."""
    def sub(m):
        caminho, _, filtro = m.group(1).partition("|")
        v = caminho_json(item, caminho)
        v = "" if v is None else str(v).strip()
        return re.sub(r"\s+", "-", v) if filtro == "slug" else v
    return re.sub(r"\{([^}]+)\}", sub, modelo)


class _Formatador(dict):
    def __missing__(self, chave: str) -> str:
        return ""


class JsonApi(Adaptador):
    tipo = "json_api"

    def coletar(self) -> Iterator[LoteBruto]:
        req = self.fonte.get("requisicao") or {}
        if not req.get("url"):
            raise ErroDeFonte("Informe requisicao.url no YAML.")
        inicio = int(req.get("pagina_inicial", 1))
        passo = int(req.get("passo", 0))
        texto_req = json.dumps(req)
        paginado = "{pagina}" in texto_req or "{deslocamento}" in texto_req
        vistos: set[str] = set()
        via_navegador = bool(req.get("abrir_pagina"))
        if req.get("inertia"):
            req = {**req, "cabecalhos": {**(req.get("cabecalhos") or {}), **self._cabecalhos_inertia(req["inertia"])}}
        try:
            if via_navegador:
                self.cliente.abrir_sessao_navegador(req["abrir_pagina"])
            # `variantes`: a mesma requisição com parâmetros diferentes (ex.: uma sala do site por vez)
            for variante in req.get("variantes") or [{}]:
                r = {**req, "params": {**(req.get("params") or {}), **variante}}
                yield from self._paginas(r, inicio, passo, paginado, vistos, via_navegador)
        finally:
            if via_navegador:
                self.cliente.fechar_sessao_navegador()

    def _cabecalhos_inertia(self, url: str) -> dict[str, str]:
        """Sites Inertia (Laravel + Vue) entregam a lista em JSON a quem manda X-Inertia e a versão do site, que vem no
        atributo data-page da página normal."""
        r = self.cliente.requisitar("GET", url)
        m = re.search(r'data-page="([^"]+)"', r.text)
        versao = None
        if m:
            try:
                versao = json.loads(html.unescape(m.group(1))).get("version")
            except ValueError:
                versao = None
        if not versao:
            raise ErroDeFonte(f"Página {url} sem data-page do Inertia: o site mudou?")
        return {"X-Inertia": "true", "X-Inertia-Version": str(versao), "X-Requested-With": "XMLHttpRequest"}

    def _paginas(self, req, inicio, passo, paginado, vistos, via_navegador) -> Iterator[LoteBruto]:
        for pagina in range(inicio, inicio + (int(req.get("paginas_max", 100)) if paginado else 1)):
            try:
                desloc = (pagina - inicio) * passo
                if via_navegador:
                    dados = self.cliente.json_via_navegador(
                        req.get("metodo", "GET").upper(),
                        _substituir(req["url"], pagina, desloc),
                        params=_substituir(req.get("params"), pagina, desloc),
                        cabecalhos=req.get("cabecalhos"),
                        corpo=_substituir(req.get("corpo"), pagina, desloc),
                    )
                else:
                    r = self.cliente.requisitar(
                        req.get("metodo", "GET").upper(),
                        _substituir(req["url"], pagina, desloc),
                        params=_substituir(req.get("params"), pagina, desloc),
                        json=_substituir(req.get("corpo"), pagina, desloc),
                        headers=req.get("cabecalhos"),
                        tentativas=int(req.get("tentativas", 3)),
                    )
                    dados = r.json() if r.content.strip() else {}  # 204/corpo vazio = lista vazia
            except Exception as e:
                self.registrar_erro(f"Página {pagina}: {e}")
                break
            itens = caminho_json(dados, self.fonte["itens"]) if self.fonte.get("itens") else dados
            if not isinstance(itens, list) or not itens:
                break
            novos = 0
            for item in itens:
                campos = Extrator(item).campos(self.fonte.get("campos") or {})
                if self.fonte.get("url_modelo"):
                    campos["url"] = campos.get("url") or _url_modelo(self.fonte["url_modelo"], item)
                if self.fonte.get("url_lote") and isinstance(item, dict):
                    campos["url"] = campos.get("url") or self.fonte["url_lote"].format_map(_Formatador(item))
                lote = self.montar(campos)
                if lote and lote.id_externo not in vistos:
                    vistos.add(lote.id_externo)
                    novos += 1
                    yield lote
            total = caminho_json(dados, self.fonte["total_paginas"]) if self.fonte.get("total_paginas") else None
            if total is None and self.fonte.get("total_itens") and passo:
                n_itens = caminho_json(dados, self.fonte["total_itens"])
                total = -(-int(n_itens) // passo) if n_itens else None
            if novos == 0 or (total and pagina - inicio + 1 >= int(total)):
                break
