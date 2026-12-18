"""Põe no mapa os imóveis sem coordenada, usando Nominatim (OpenStreetMap) com cache.

Tenta do mais preciso ao menos preciso: endereço completo → bairro → cidade, e grava a precisão obtida.
Respeita o limite de 1 requisição por segundo do Nominatim público. Para volume grande, troque
NOMINATIM_URL por uma instância própria ou outro provedor.
"""
from __future__ import annotations

import logging
import os
import re
import time

import httpx
from psycopg.types.json import Jsonb

from .config import config
from .localidade import localidades_do_titulo, variantes_bairro, via_e_numero

log = logging.getLogger(__name__)
TITULO = "(select l.titulo from lote l where l.imovel_id = i.id and l.status in ('ativo','suspenso') order by l.id limit 1)"
NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")


ORDEM_PRECISAO = {"cidade": 0, "bairro": 1, "rua": 2, "endereco": 3}
RAIO_GRAUS = 0.6  # ~65 km em volta do centro da cidade: a busca fica dentro da cidade (e das regiões administrativas do DF)


def consultas(im: dict) -> list[tuple[str, str]]:
    """Consultas do mais preciso ao menos preciso, sempre terminando na cidade:
    endereço (rua + número) → rua → bairro (limpo, depois o 'pai' entre parênteses) → lugar do título → cidade."""
    cidade, uf = im.get("cidade"), im.get("uf")
    if not cidade or not uf:
        return []
    base = f"{cidade}, {uf}, Brasil"
    out: list[tuple[str, str]] = []
    via, numero = via_e_numero(im.get("endereco"))
    if via and numero:
        out.append((f"{via}, {numero}, {base}", "endereco"))
    if via:
        out.append((f"{via}, {base}", "rua"))
    for nome in variantes_bairro(im.get("bairro")) + localidades_do_titulo(im.get("titulo"), cidade, uf):
        q = f"{nome}, {base}"
        if q not in (c for c, _ in out):
            out.append((q, "bairro"))
    out.append((base, "cidade"))
    return out


class Geocodificador:
    def __init__(self, conn, transport: httpx.BaseTransport | None = None, intervalo: float = 1.1):
        self.conn = conn
        self.intervalo = intervalo
        self.http = httpx.Client(headers={"User-Agent": config.user_agent}, timeout=30, transport=transport)
        self._ultimo = 0.0

    def _buscar(self, consulta: str, centro: tuple[float, float] | None = None) -> tuple[float, float, dict] | None:
        """`centro` (lat, lon da cidade) limita a busca a ~65 km em volta: nome de rua e de bairro se repete pelo país."""
        with self.conn.cursor() as cur:
            cur.execute("select lat, lon, resposta from geocache where consulta = %s", (consulta,))
            r = cur.fetchone()
        if r:
            return (r["lat"], r["lon"], r["resposta"]) if r["lat"] is not None else None
        espera = self.intervalo - (time.monotonic() - self._ultimo)
        if espera > 0:
            time.sleep(espera)
        self._ultimo = time.monotonic()
        params: dict = {"q": consulta, "format": "jsonv2", "countrycodes": "br", "limit": 1}
        if centro:
            lat, lon = centro
            params.update(viewbox=f"{lon - RAIO_GRAUS},{lat + RAIO_GRAUS},{lon + RAIO_GRAUS},{lat - RAIO_GRAUS}", bounded=1)
        resp = self.http.get(NOMINATIM_URL, params=params)
        resp.raise_for_status()
        dados = resp.json()
        achado = dados[0] if dados else None
        with self.conn.cursor() as cur:
            cur.execute(
                """insert into geocache (consulta, lat, lon, precisao, fonte, resposta) values (%s, %s, %s, %s, 'nominatim', %s)
                   on conflict (consulta) do nothing""",
                (consulta, float(achado["lat"]) if achado else None, float(achado["lon"]) if achado else None,
                 achado.get("type") if achado else None, Jsonb(achado or {})),
            )
        self.conn.commit()
        return (float(achado["lat"]), float(achado["lon"]), achado) if achado else None

    def pendentes(self, limite: int) -> list[dict]:
        with self.conn.cursor() as cur:
            cur.execute(
                f"""select i.id, i.endereco, i.bairro, i.cidade, i.uf, {TITULO} as titulo from imovel i
                   where i.geom is null and i.cidade is not null and i.uf is not null
                     and exists (select 1 from lote l where l.imovel_id = i.id and l.status in ('ativo','suspenso'))
                   order by i.id limit %s""",
                (limite,),
            )
            return cur.fetchall()

    def refinaveis(self) -> list[dict]:
        """Imóveis que hoje estão só no centro da cidade (têm endereço, bairro ou título para tentar bairro)."""
        with self.conn.cursor() as cur:
            cur.execute(
                f"""select i.id, i.endereco, i.bairro, i.cidade, i.uf, {TITULO} as titulo from imovel i
                   where i.geo_precisao = 'cidade' and i.cidade is not null and i.uf is not null
                     and exists (select 1 from lote l where l.imovel_id = i.id and l.status in ('ativo','suspenso'))
                   order by i.id""",
            )
            return cur.fetchall()

    def refinaveis_endereco(self) -> list[dict]:
        """Imóveis no centro da cidade ou do bairro que têm endereço: tentam rua e número."""
        with self.conn.cursor() as cur:
            cur.execute(
                f"""select i.id, i.endereco, i.bairro, i.cidade, i.uf, i.geo_precisao, {TITULO} as titulo from imovel i
                   where i.geo_precisao in ('cidade', 'bairro') and i.endereco is not null and i.cidade is not null and i.uf is not null
                     and exists (select 1 from lote l where l.imovel_id = i.id and l.status in ('ativo','suspenso'))
                   order by i.id""",
            )
            return cur.fetchall()

    def _gravar(self, im_id: int, lat: float, lon: float, precisao: str) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """update imovel set geom = st_setsrid(st_makepoint(%s, %s), 4326)::geography,
                   geo_precisao = %s, geo_fonte = 'nominatim', atualizado_em = now() where id = %s""",
                (lon, lat, precisao, im_id),
            )
        self.conn.commit()

    def executar(self, limite: int = 100000, max_segundos: float = 1200) -> dict[str, int]:
        """Duas passadas, para ninguém ficar fora do mapa esperando na fila:
        1) todo imóvel sem ponto ganha o centro da cidade (poucas consultas distintas, quase tudo vem do cache);
        2) com o tempo que sobra, os que estão só na cidade tentam endereço e bairro (o que já falhou está no cache e custa nada).
        O tempo (`max_segundos`) é o limite real: a rodada para limpa e continua na próxima."""
        cont = {"endereco": 0, "rua": 0, "bairro": 0, "cidade": 0, "falhou": 0, "refinados": 0}
        inicio = time.monotonic()

        def acabou() -> bool:
            return time.monotonic() - inicio > max_segundos

        for im in self.pendentes(limite):
            if acabou():
                break
            todas = consultas(im)
            if not todas:  # sem cidade ou sem UF: não há o que consultar
                cont["falhou"] += 1
                continue
            consulta, precisao = todas[-1]  # a da cidade
            try:
                r = self._buscar(consulta)
            except httpx.HTTPError as e:
                log.warning("Geocodificação falhou (%s): %s", consulta, e)
                r = None
            if r:
                self._gravar(im["id"], r[0], r[1], precisao)
                cont["cidade"] += 1
            else:
                cont["falhou"] += 1

        def refinar(imoveis: list[dict], niveis: tuple[str, ...]) -> None:
            for im in imoveis:
                if acabou():
                    return
                atual = ORDEM_PRECISAO.get(im.get("geo_precisao") or "cidade", 0)
                todas = [(q, p) for q, p in consultas(im) if p in niveis and ORDEM_PRECISAO[p] > atual]
                if not todas:
                    continue
                try:
                    centro = self._buscar(consultas(im)[-1][0])  # centro da cidade (do cache)
                except httpx.HTTPError:
                    centro = None
                for consulta, precisao in todas:
                    try:
                        r = self._buscar(consulta, (centro[0], centro[1]) if centro else None)
                    except httpx.HTTPError as e:
                        log.warning("Geocodificação falhou (%s): %s", consulta, e)
                        r = None
                    if r:
                        self._gravar(im["id"], r[0], r[1], precisao)
                        cont[precisao] += 1
                        cont["refinados"] += 1
                        break

        # 2) bairro (poucas consultas distintas: imóveis do mesmo bairro dividem o cache); 3) rua e número, que é caro e fica por último
        refinar(self.refinaveis(), ("bairro",))
        refinar(self.refinaveis_endereco(), ("endereco", "rua"))
        return cont
