"""Completa cada lote com o que a página dele diz e a listagem não traz (área, matrícula, edital, fotos...).

Ligado por fonte no YAML, sem IA e sem mudar o adaptador da fonte:

    detalhe_pagina:
      max_por_execucao: 150        # páginas lidas por rodada (o resto fica para as próximas)
      cache_dias: 30               # tempo até reler uma página já lida
      formato: html                # ou json_em_atributo (+ seletor/attr): página que embute o JSON do lote (Inertia/Nuxt)
      campos: {area_total: {css: ..., regex: ...}, matricula: {...}}   # mesma linguagem de adaptadores/extracao.py

Só preenche o que o adaptador não trouxe, nunca troca o que a listagem já disse. Respeita o robots.txt e o
intervalo entre requisições (é o mesmo Cliente da coleta); se o site recusar (403/429), para de ler a fonte nesta
rodada e tenta de novo depois, sem contorno.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Iterator

import httpx
from bs4 import BeautifulSoup
from psycopg.types.json import Jsonb

from .adaptadores.extracao import Extrator
from .banco import conectar
from .http import BloqueadoPorRobots
from .modelos import LoteBruto

log = logging.getLogger(__name__)

PREFIXO = "pg:"
RETENTAR_FALHA_HORAS = 24
FALHAS_SEGUIDAS_PARA_PARAR = 5
CAMPOS_VETADOS = {"id_externo", "url", "titulo"}  # a página nunca muda a identidade do lote


class CachePagina:
    """Resultado da leitura de cada página, em `pagina_cache` (chave `pg:<url>`). Reabre a conexão se o banco a derrubar."""

    def __init__(self, abrir=conectar):
        self._abrir = abrir
        self._conn = None

    def _c(self):
        if self._conn is None or self._conn.closed or self._conn.broken:
            self._conn = self._abrir()
        return self._conn

    def ler(self, chave: str) -> tuple[dict, datetime] | None:
        try:
            with self._c().cursor() as cur:
                cur.execute("select extraido, atualizado_em from pagina_cache where url = %s", (chave,))
                r = cur.fetchone()
            self._c().rollback()
        except Exception:  # noqa: BLE001
            self._conn = None
            return None
        if not r:
            return None
        em = r["atualizado_em"]
        return (r["extraido"] or {}, em if em.tzinfo else em.replace(tzinfo=timezone.utc))

    def gravar(self, chave: str, dados: dict) -> None:
        try:
            with self._c().cursor() as cur:
                cur.execute(
                    """insert into pagina_cache (url, hash_texto, extraido) values (%s, %s, %s)
                       on conflict (url) do update set extraido = excluded.extraido, atualizado_em = now()""",
                    (chave, "detalhe_pagina", Jsonb(dados)),
                )
            self._c().commit()
        except Exception:  # noqa: BLE001
            self._conn = None

    def fechar(self) -> None:
        try:
            if self._conn is not None:
                self._conn.close()
        except Exception:  # noqa: BLE001
            pass


def _vazio(v: Any) -> bool:
    return v in (None, "", [], {})


def extrair_campos(html: str, url: str, config: dict) -> dict[str, Any]:
    """Aplica `campos` do YAML à página. Devolve só o que achou."""
    sopa = BeautifulSoup(html, "lxml")
    if config.get("formato") == "json_em_atributo":
        no = sopa.select_one(config.get("seletor") or "[data-page]")
        try:
            contexto: Any = json.loads(no.get(config.get("attr") or "data-page")) if no is not None else None
        except (TypeError, ValueError):
            contexto = None
        if contexto is None:
            return {}
        ex = Extrator(contexto, url=url)
    else:
        ex = Extrator(sopa, url=url, pagina=sopa)
    return {k: v for k, v in ex.campos(config.get("campos") or {}).items() if k not in CAMPOS_VETADOS and not _vazio(v)}


def aplicar(bruto: LoteBruto, campos: dict[str, Any]) -> list[str]:
    """Preenche no lote o que ele não tinha. Devolve os nomes dos campos preenchidos."""
    preenchidos = []
    for k, v in campos.items():
        if k in CAMPOS_VETADOS or k not in LoteBruto.model_fields:
            continue
        if k == "fotos":  # sempre lista de endereços, sem repetição
            v = [v] if isinstance(v, str) else v
            v = list(dict.fromkeys(x for x in (v or []) if isinstance(x, str) and x))
        if _vazio(getattr(bruto, k, None)) and not _vazio(v):
            setattr(bruto, k, v)
            preenchidos.append(k)
    return preenchidos


class LeitorDePagina:
    def __init__(self, fonte: dict, cliente, cache: CachePagina | Any, agora=time.monotonic):
        self.config = fonte["detalhe_pagina"]
        self.fonte_id = fonte["id"]
        self.cliente = cliente
        self.cache = cache
        self._agora = agora
        self.max_n = int(self.config.get("max_por_execucao") or 150)
        self.max_s = float(self.config.get("max_segundos") or 600)
        self.validade = timedelta(days=float(self.config.get("cache_dias") or 30))
        # assinatura dos campos pedidos: se o YAML ganhar campo novo, as páginas já lidas são relidas (aos poucos, pelo teto da rodada)
        self.assinatura = ",".join(sorted(self.config.get("campos") or {}))
        self.lidas = self.falhas = self.seguidas = 0
        self.parou = False
        self._inicio = agora()

    def _precisa(self, bruto: LoteBruto) -> bool:
        return any(_vazio(getattr(bruto, k, None)) for k in (self.config.get("campos") or {}) if k in LoteBruto.model_fields)

    def completar(self, bruto: LoteBruto) -> LoteBruto:
        if not bruto.url or not self._precisa(bruto):
            return bruto
        chave = PREFIXO + bruto.url
        agora = datetime.now(timezone.utc)
        antigo = self.cache.ler(chave)
        if antigo:
            dados, em = antigo
            if dados.get("falhou_em"):
                if agora - em < timedelta(hours=RETENTAR_FALHA_HORAS):
                    return bruto
            elif agora - em < self.validade and dados.get("_sig") == self.assinatura:
                aplicar(bruto, dados)
                return bruto
        if self.parou or self.lidas >= self.max_n or self._agora() - self._inicio > self.max_s:
            if antigo and not antigo[0].get("falhou_em"):
                aplicar(bruto, antigo[0])  # vencida, mas melhor que nada até a próxima rodada
            return bruto
        try:
            r = self.cliente.get(bruto.url, tentativas=2)
            campos = extrair_campos(r.text, bruto.url, self.config)
        except BloqueadoPorRobots:
            log.warning("[%s] robots.txt não permite ler %s", self.fonte_id, bruto.url)
            self.cache.gravar(chave, {"falhou_em": agora.isoformat(timespec="seconds"), "motivo": "robots"})
            return bruto
        except (httpx.HTTPError, ValueError) as e:
            self.falhas += 1
            self.seguidas += 1
            self.cache.gravar(chave, {"falhou_em": agora.isoformat(timespec="seconds"), "motivo": type(e).__name__})
            if self.seguidas >= FALHAS_SEGUIDAS_PARA_PARAR:
                self.parou = True
                log.warning("[%s] %d falhas seguidas lendo páginas de lote; parando por esta rodada", self.fonte_id, self.seguidas)
            return bruto
        self.lidas += 1
        self.seguidas = 0
        self.cache.gravar(chave, {**campos, "lido_em": agora.isoformat(timespec="seconds"), "_sig": self.assinatura})
        aplicar(bruto, campos)
        return bruto

    def envolver(self, lotes: Iterable[LoteBruto]) -> Iterator[LoteBruto]:
        for b in lotes:
            yield self.completar(b)
