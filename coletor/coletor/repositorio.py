"""Grava lotes no banco preservando o histórico e ligando cada lote à ficha única do imóvel."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import dedup
from .modelos import Lote

LOTE_VISTOS = 200  # quantos lotes "sem mudança" juntar antes de gravar o "visto agora"
VALIDADE_LOTES_SEGUNDOS = 300  # os lotes da fonte lidos de uma vez valem por isto; depois são lidos de novo
SQL_LOTE = "select id_externo, id, hash_conteudo, status, imovel_id, lance_minimo, data_praca1, data_praca2, dados from lote"
CAMPOS_LOTE = [
    "url", "titulo", "descricao", "modalidade", "status", "valor_avaliacao", "lance_minimo",
    "praca_atual", "data_praca1", "valor_praca1", "data_praca2", "valor_praca2", "ocupacao",
    "aceita_financiamento", "aceita_fgts", "aceita_parcelamento", "debitos_por_conta", "leiloeiro", "comitente", "processo", "edital_url", "fotos",
]
CAMPOS_IMOVEL = [
    "tipo", "uf", "cidade", "bairro", "endereco", "endereco_normalizado", "area_privativa",
    "area_total", "area_terreno", "quartos", "vagas", "matricula", "cartorio",
]
PROPORCAO_MINIMA_PARA_REMOVER = 0.5
# Lote que sumiu da fonte há DIAS_SEM_VER dias e cuja última praça já passou há DIAS_PRACA_VENCIDA dias está encerrado,
# mesmo quando a leitura foi parcial (a regra dos 50% protege contra coletor quebrado, mas deixava lote vencido "ativo" para sempre).
DIAS_SEM_VER = 3
DIAS_PRACA_VENCIDA = 7


def _json_padrao(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    raise TypeError(type(v))


def snapshot(lote: Lote) -> dict[str, Any]:
    return json.loads(json.dumps(lote.model_dump(), default=_json_padrao))


# contador de visitas que algumas páginas escrevem dentro da descrição ("Nº de visitas: 7127"): muda a cada leitura
_VISITAS = re.compile(r"N[ºo°]\s*de\s*visitas:\s*\d+", re.IGNORECASE)


# campos grandes que quase nunca mudam: no histórico, só entram quando diferem do último valor guardado
CAMPOS_PESADOS = ("descricao", "fotos", "dados")


def enxugar(cur, lote_id: int, snap: dict[str, Any]) -> dict[str, Any]:
    """Tira do snapshot os campos pesados iguais aos da última leitura que os tem. Chave ausente = não mudou."""
    cur.execute(
        """select distinct on (k.key) k.key, k.value
           from leitura l, jsonb_each(l.snapshot) k
           where l.lote_id = %s and k.key = any(%s)
           order by k.key, l.id desc""",
        (lote_id, list(CAMPOS_PESADOS)),
    )
    anteriores = {r["key"]: r["value"] for r in cur.fetchall()}
    return {k: v for k, v in snap.items() if k not in anteriores or anteriores[k] != v}


def hash_lote(lote: Lote) -> str:
    """Hash do conteúdo relevante. `dados` fica de fora (campos voláteis como visualizações), e o contador
    de visitas dentro da descrição também: senão todo lote da fonte vira "alterado" a cada rodada."""
    d = snapshot(lote)
    d.pop("dados", None)
    if isinstance(d.get("descricao"), str):
        d["descricao"] = _VISITAS.sub("Nº de visitas: -", d["descricao"])
    # campos criados depois (migração 003): sem valor, ficam fora do hash para não marcar
    # todos os lotes antigos como "alterado" na primeira coleta depois da atualização
    for campo, vazio in (("aceita_parcelamento", None), ("debitos_por_conta", "nao_informado")):
        if d.get(campo) == vazio:
            d.pop(campo, None)
    return hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()


@dataclass
class Contadores:
    lidos: int = 0
    novos: int = 0
    alterados: int = 0
    iguais: int = 0
    removidos: int = 0
    erros: int = 0
    vistos: set[int] = field(default_factory=set)


class Repositorio:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn
        self._vistos_pendentes: list[int] = []
        self._lotes: dict[tuple[str, str], dict] = {}
        self._lidos_em: dict[str, float] = {}

    def _lote_gravado(self, cur, fonte_id: str, id_externo: str) -> dict | None:
        """O que já está no banco sobre o lote. Lê a fonte inteira de uma vez (uma consulta por lote custava horas
        numa rodada grande). Cada lote é usado uma vez: o que não está na memória é consultado no banco."""
        agora = time.monotonic()
        if agora - self._lidos_em.get(fonte_id, float("-inf")) > VALIDADE_LOTES_SEGUNDOS:
            cur.execute(f"{SQL_LOTE} where fonte_id = %s", (fonte_id,))
            self._lotes = {k: v for k, v in self._lotes.items() if k[0] != fonte_id}
            self._lotes.update({(fonte_id, r["id_externo"]): r for r in cur.fetchall()})
            self._lidos_em[fonte_id] = agora
        achado = self._lotes.pop((fonte_id, id_externo), None)
        if achado is None:
            cur.execute(f"{SQL_LOTE} where fonte_id = %s and id_externo = %s", (fonte_id, id_externo))
            achado = cur.fetchone()
        return achado

    # ------------------------------------------------------------ fontes

    def sincronizar_fonte(self, f: dict[str, Any]) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                insert into fonte (id, nome, site, tipo_adaptador, plataforma, comitente, uf, ativa, config)
                values (%(id)s, %(nome)s, %(site)s, %(tipo)s, %(plataforma)s, %(comitente)s, %(uf)s, %(ativa)s, %(config)s)
                on conflict (id) do update set
                    nome = excluded.nome, site = excluded.site, tipo_adaptador = excluded.tipo_adaptador,
                    plataforma = excluded.plataforma, comitente = excluded.comitente, uf = excluded.uf, ativa = excluded.ativa,
                    config = excluded.config, atualizado_em = now()
                """,
                {
                    "id": f["id"], "nome": f.get("nome", f["id"]), "site": f.get("site"),
                    "tipo": f["tipo"], "plataforma": f.get("plataforma"), "comitente": f.get("comitente"),
                    "uf": f.get("uf", []),
                    "ativa": f.get("ativa", True), "config": Jsonb(f),
                },
            )
        self.conn.commit()

    # ------------------------------------------------------------ execuções

    def iniciar_execucao(self, fonte_id: str) -> int:
        with self.conn.cursor() as cur:
            cur.execute("insert into execucao_coleta (fonte_id) values (%s) returning id", (fonte_id,))
            eid = cur.fetchone()["id"]
        self.conn.commit()
        return eid

    def ativos(self, fonte_id: str) -> int:
        with self.conn.cursor() as cur:
            cur.execute("select count(*) n from lote where fonte_id = %s and status in ('ativo','suspenso')", (fonte_id,))
            n = cur.fetchone()["n"]
        # fecha a transação de leitura aqui: o que vem depois (buscar os lotes no site) pode ser
        # lento, e uma conexão parada em transação aberta é derrubada pelo Postgres por inatividade.
        self.conn.commit()
        return n

    def finalizar_execucao(
        self, execucao_id: int, fonte_id: str, c: Contadores, ativos_antes: int,
        concluida: bool, mensagem: str | None = None,
    ) -> str:
        """Fecha a execução. Só marca lotes como removidos se a leitura foi completa e plausível."""
        self.descarregar_vistos()
        status = "ok" if concluida and c.erros == 0 else ("parcial" if concluida else "erro")
        # remoção só com leitura limpa e completa: sem erros e com volume plausível
        pode_remover = (
            status == "ok" and c.lidos > 0 and c.lidos >= PROPORCAO_MINIMA_PARA_REMOVER * ativos_antes
        )
        if status == "ok" and not pode_remover and ativos_antes:
            status = "parcial"
            mensagem = (mensagem or "") + (
                f" Leu {c.lidos} de {ativos_antes} lotes ativos: remoções não aplicadas (possível coletor quebrado)."
            )
        if concluida and c.lidos == 0 and not ativos_antes:
            # não é erro (o site pode não ter imóveis hoje), mas não pode passar em branco: fica escrito no log da execução
            mensagem = ((mensagem or "") + " Nenhum lote encontrado (site sem imóveis hoje, ou o leitor não reconhece a página).").strip()
        with self.conn.cursor() as cur:
            if pode_remover:
                cur.execute(
                    """
                    select id, hash_conteudo, imovel_id from lote
                    where fonte_id = %s and status in ('ativo','suspenso') and not (id = any(%s))
                    """,
                    (fonte_id, list(c.vistos)),
                )
                self._remover(cur, cur.fetchall(), execucao_id, c)
            elif concluida:
                # leitura parcial: só encerra o que já venceu e não aparece mais (ver DIAS_SEM_VER)
                cur.execute(
                    """
                    select id, hash_conteudo, imovel_id from lote
                    where fonte_id = %s and status in ('ativo','suspenso') and not (id = any(%s))
                      and ultimo_visto_em < now() - make_interval(days => %s)
                      and coalesce(data_praca2, data_praca1) < now() - make_interval(days => %s)
                    """,
                    (fonte_id, list(c.vistos), DIAS_SEM_VER, DIAS_PRACA_VENCIDA),
                )
                vencidos = cur.fetchall()
                self._remover(cur, vencidos, execucao_id, c)
                if vencidos:
                    mensagem = ((mensagem or "") + f" {len(vencidos)} lote(s) encerrado(s): sumiram da fonte e a praça já passou.").strip()
            cur.execute(
                """
                update execucao_coleta set finalizada_em = now(), status = %s, lotes_lidos = %s,
                    lotes_novos = %s, lotes_alterados = %s, lotes_removidos = %s, erros = %s, mensagem = %s
                where id = %s
                """,
                (status, c.lidos, c.novos, c.alterados, c.removidos, c.erros, (mensagem or "").strip() or None, execucao_id),
            )
        self.conn.commit()
        return status

    def _remover(self, cur, linhas, execucao_id: int, c: Contadores) -> None:
        """Marca lotes como removidos (o histórico fica: cada remoção vira uma linha em `leitura`)."""
        for r in linhas:
            cur.execute("update lote set status = 'removido' where id = %s", (r["id"],))
            cur.execute(
                """insert into leitura (lote_id, execucao_id, evento, hash_conteudo, status, snapshot)
                   values (%s, %s, 'removido', %s, 'removido', '{}'::jsonb)""",
                (r["id"], execucao_id, r["hash_conteudo"]),
            )
            c.removidos += 1
            # só avisa "imóvel indisponível" se não sobrou nenhum outro lote ativo dessa ficha
            if r["imovel_id"] is not None:
                cur.execute(
                    "select 1 from lote where imovel_id = %s and status in ('ativo','suspenso') limit 1",
                    (r["imovel_id"],),
                )
                if cur.fetchone() is None and self._tem_alerta_ativo(cur, r["imovel_id"]):
                    cur.execute(
                        """insert into evento_alerta (imovel_id, lote_id, tipo, valor_anterior, valor_novo)
                           values (%s, %s, 'indisponivel', 'ativo', 'removido')""",
                        (r["imovel_id"], r["id"]),
                    )

    # ------------------------------------------------------------ imóvel

    def _resolver_imovel(self, cur, lote: Lote, fonte_id: str, imovel_atual: int | None) -> int:
        ks = dedup.chaves(lote, fonte_id)
        imovel_id = imovel_atual
        if imovel_id is None:
            cur.execute(
                """select imovel_id from imovel_chave where chave = any(%s)
                   order by array_position(%s, chave) limit 1""",
                (ks, ks),
            )
            r = cur.fetchone()
            imovel_id = r["imovel_id"] if r else None
        valores = {c: getattr(lote, c) for c in CAMPOS_IMOVEL}
        if imovel_id is None:
            cur.execute(
                f"""insert into imovel ({', '.join(CAMPOS_IMOVEL)}, geom, geo_precisao, geo_fonte)
                    values ({', '.join('%(' + c + ')s' for c in CAMPOS_IMOVEL)},
                            case when %(lat)s::float8 is null then null
                                 else st_setsrid(st_makepoint(%(lon)s::float8, %(lat)s::float8), 4326)::geography end,
                            case when %(lat)s::float8 is null then null else 'fonte' end,
                            case when %(lat)s::float8 is null then null else %(fonte)s end)
                    returning id""",
                {**valores, "lat": lote.lat, "lon": lote.lon, "fonte": fonte_id},
            )
            imovel_id = cur.fetchone()["id"]
        else:
            # completa o que falta, sem sobrescrever o que já se sabe
            sets = ", ".join(f"{c} = coalesce({c}, %({c})s)" for c in CAMPOS_IMOVEL)
            cur.execute(
                f"""update imovel set {sets},
                        geom = coalesce(geom, case when %(lat)s::float8 is null then null
                            else st_setsrid(st_makepoint(%(lon)s::float8, %(lat)s::float8), 4326)::geography end),
                        geo_precisao = coalesce(geo_precisao, case when %(lat)s::float8 is null then null else 'fonte' end),
                        atualizado_em = now()
                    where id = %(id)s""",
                {**valores, "lat": lote.lat, "lon": lote.lon, "id": imovel_id},
            )
        for k in ks:
            cur.execute(
                "insert into imovel_chave (chave, imovel_id) values (%s, %s) on conflict do nothing",
                (k, imovel_id),
            )
        return imovel_id

    # ------------------------------------------------------------ lote

    def _tem_alerta_ativo(self, cur, imovel_id: int) -> bool:
        cur.execute(
            "select 1 from alerta where imovel_id = %s and tipo = 'imovel' and ativo = true limit 1",
            (imovel_id,),
        )
        return cur.fetchone() is not None

    def _registrar_eventos_alerta(self, cur, imovel_id: int, lote_id: int, atual: dict, lote: Lote) -> None:
        """Compara os valores antigos x novos do lote e enfileira eventos para quem tem alerta desse imóvel.
        Não apaga nem sobrescreve: cada mudança vira uma linha nova em evento_alerta."""
        if not self._tem_alerta_ativo(cur, imovel_id):
            return
        eventos: list[tuple[str, Any, Any]] = []
        if atual["lance_minimo"] != lote.lance_minimo:
            eventos.append(("preco", atual["lance_minimo"], lote.lance_minimo))
        if atual["data_praca1"] != lote.data_praca1 or atual["data_praca2"] != lote.data_praca2:
            anterior = atual["data_praca1"] or atual["data_praca2"]
            novo = lote.data_praca1 or lote.data_praca2
            if anterior != novo:
                eventos.append(("data", anterior, novo))
        if atual["status"] != lote.status and lote.status == "suspenso":
            eventos.append(("suspenso", atual["status"], lote.status))
        for tipo, anterior, novo in eventos:
            cur.execute(
                """insert into evento_alerta (imovel_id, lote_id, tipo, valor_anterior, valor_novo)
                   values (%s, %s, %s, %s, %s)""",
                (
                    imovel_id, lote_id, tipo,
                    str(anterior) if anterior is not None else None,
                    str(novo) if novo is not None else None,
                ),
            )

    def descarregar_vistos(self, cur=None) -> None:
        """Marca de uma vez os lotes lidos sem mudança como vistos agora."""
        if not self._vistos_pendentes:
            return
        ids, self._vistos_pendentes = self._vistos_pendentes, []
        if cur is not None:
            cur.execute("update lote set ultimo_visto_em = now() where id = any(%s)", (ids,))
            return
        with self.conn.cursor() as cur2:
            cur2.execute("update lote set ultimo_visto_em = now() where id = any(%s)", (ids,))
        self.conn.commit()

    def gravar(self, fonte_id: str, lote: Lote, execucao_id: int, c: Contadores) -> str:
        """Insere ou atualiza o lote. Grava leitura só quando algo mudou. Devolve o evento."""
        h = hash_lote(lote)
        snap = snapshot(lote)
        with self.conn.cursor() as cur:
            atual = self._lote_gravado(cur, fonte_id, lote.id_externo)
            if (
                atual is not None and atual["status"] != "removido" and atual["imovel_id"] is not None
                and atual["hash_conteudo"] == h and atual["dados"] == lote.dados
            ):
                # lote igual ao já gravado: nada a atualizar além de "visto agora". Fazer isso em lote (poucas idas
                # ao banco) em vez de reescrever lote, imóvel e chaves a cada leitura (~1 s por lote na nuvem).
                self._vistos_pendentes.append(atual["id"])
                c.iguais += 1
                c.lidos += 1
                c.vistos.add(atual["id"])
                if len(self._vistos_pendentes) >= LOTE_VISTOS:
                    self.descarregar_vistos(cur)
                    self.conn.commit()
                return "igual"
            imovel_id = self._resolver_imovel(cur, lote, fonte_id, atual["imovel_id"] if atual else None)
            valores = {c_: getattr(lote, c_) for c_ in CAMPOS_LOTE}
            valores.update(dados=Jsonb(lote.dados), hash=h, imovel_id=imovel_id)

            if atual is None:
                cur.execute(
                    f"""insert into lote (fonte_id, id_externo, imovel_id, {', '.join(CAMPOS_LOTE)}, dados, hash_conteudo)
                        values (%(fonte)s, %(idx)s, %(imovel_id)s, {', '.join('%(' + x + ')s' for x in CAMPOS_LOTE)},
                                %(dados)s, %(hash)s)
                        returning id""",
                    {**valores, "fonte": fonte_id, "idx": lote.id_externo},
                )
                lote_id, evento = cur.fetchone()["id"], "novo"
                c.novos += 1
            else:
                lote_id = atual["id"]
                reapareceu = atual["status"] == "removido"
                mudou = atual["hash_conteudo"] != h
                # fotos: leitura sem foto (ex.: o CSV da Caixa) não apaga as já guardadas (pela coleta ou pelo site)
                sets = ", ".join(
                    "fotos = case when cardinality(%(fotos)s::text[]) > 0 then %(fotos)s::text[] else lote.fotos end"
                    if x == "fotos" else f"{x} = %({x})s"
                    for x in CAMPOS_LOTE
                )
                cur.execute(
                    f"""update lote set {sets}, dados = %(dados)s, hash_conteudo = %(hash)s,
                            imovel_id = %(imovel_id)s, ultimo_visto_em = now()
                        where id = %(lote_id)s""",
                    {**valores, "lote_id": lote_id},
                )
                evento = "reaparecido" if reapareceu else ("alterado" if mudou else "igual")
                if evento == "igual":
                    c.iguais += 1
                else:
                    c.alterados += 1
                if evento != "igual":
                    self._registrar_eventos_alerta(cur, imovel_id, lote_id, atual, lote)

            if evento != "igual":
                if evento != "novo":
                    snap = enxugar(cur, lote_id, snap)
                cur.execute(
                    """insert into leitura (lote_id, execucao_id, evento, hash_conteudo, status, lance_minimo, praca_atual, snapshot)
                       values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (lote_id, execucao_id, evento, h, lote.status, lote.lance_minimo, lote.praca_atual, Jsonb(snap)),
                )
        self.conn.commit()
        c.lidos += 1
        c.vistos.add(lote_id)
        return evento
