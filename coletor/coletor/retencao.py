"""Retenção do histórico: lote fora do leilão há mais de N dias troca as leituras por uma linha-resumo (`lote_resumo`).

Vale para lotes removidos, encerrados, arrematados ou desertos cujo `ultimo_visto_em` é mais antigo que o prazo.
Lote ativo, ou visto há pouco, nunca é tocado. O lote (`lote`) fica; só a `leitura` dele é trocada pelo resumo.
Se o lote reaparecer depois, o coletor grava uma leitura `reaparecido` com o snapshot completo (não há mais "última
leitura" para comparar) e o resumo é somado ao que vier na próxima retenção.
"""
from __future__ import annotations

from typing import Any

STATUS_FORA = ("removido", "encerrado", "arrematado", "deserto")

_ELEGIVEIS = """
    from lote l
    where l.status = any(%(status)s)
      and l.ultimo_visto_em < now() - make_interval(days => %(dias)s)
      and exists (select 1 from leitura le where le.lote_id = l.id)
"""


def previa(conn, dias: int = 90) -> dict[str, Any]:
    """O que seria resumido, sem alterar nada."""
    with conn.cursor() as cur:
        cur.execute(
            f"""select count(*) lotes,
                       coalesce(sum((select count(*) from leitura le where le.lote_id = l.id)), 0) leituras,
                       coalesce(sum((select sum(pg_column_size(le.snapshot)) from leitura le where le.lote_id = l.id)), 0) bytes_snapshot
                {_ELEGIVEIS}""",
            {"status": list(STATUS_FORA), "dias": dias},
        )
        r = cur.fetchone()
    return {"lotes": int(r["lotes"]), "leituras": int(r["leituras"]), "bytes_snapshot": int(r["bytes_snapshot"])}


def aplicar(conn, dias: int = 90, por_lote: int = 2000, limite: int | None = None) -> dict[str, int]:
    """Resume e apaga as leituras dos lotes elegíveis, em lotes de `por_lote` lotes por transação."""
    total = {"lotes": 0, "leituras": 0}
    while limite is None or total["lotes"] < limite:
        n = por_lote if limite is None else min(por_lote, limite - total["lotes"])
        with conn.cursor() as cur:
            cur.execute(
                f"select l.id {_ELEGIVEIS} order by l.id limit %(n)s",
                {"status": list(STATUS_FORA), "dias": dias, "n": n},
            )
            ids = [r["id"] for r in cur.fetchall()]
            if not ids:
                break
            cur.execute(
                """insert into lote_resumo (lote_id, status_final, primeira_leitura_em, ultima_leitura_em, removido_em, n_leituras,
                                            lance_inicial, lance_final, lance_menor, lance_maior, praca_final)
                   select le.lote_id, l.status, min(le.lida_em), max(le.lida_em),
                          max(le.lida_em) filter (where le.evento = 'removido'), count(*),
                          (array_agg(le.lance_minimo order by le.lida_em, le.id) filter (where le.lance_minimo is not null))[1],
                          (array_agg(le.lance_minimo order by le.lida_em desc, le.id desc) filter (where le.lance_minimo is not null))[1],
                          min(le.lance_minimo), max(le.lance_minimo),
                          (array_agg(le.praca_atual order by le.lida_em desc, le.id desc) filter (where le.praca_atual is not null))[1]
                   from leitura le join lote l on l.id = le.lote_id
                   where le.lote_id = any(%s)
                   group by le.lote_id, l.status
                   on conflict (lote_id) do update set
                       status_final        = excluded.status_final,
                       primeira_leitura_em = least(lote_resumo.primeira_leitura_em, excluded.primeira_leitura_em),
                       ultima_leitura_em   = greatest(lote_resumo.ultima_leitura_em, excluded.ultima_leitura_em),
                       removido_em         = coalesce(excluded.removido_em, lote_resumo.removido_em),
                       n_leituras          = lote_resumo.n_leituras + excluded.n_leituras,
                       lance_final         = coalesce(excluded.lance_final, lote_resumo.lance_final),
                       lance_menor         = least(lote_resumo.lance_menor, excluded.lance_menor),
                       lance_maior         = greatest(lote_resumo.lance_maior, excluded.lance_maior),
                       praca_final         = coalesce(excluded.praca_final, lote_resumo.praca_final),
                       resumido_em         = now()""",
                (ids,),
            )
            cur.execute("delete from leitura where lote_id = any(%s)", (ids,))
            total["leituras"] += cur.rowcount
        conn.commit()  # resumo e apagamento na mesma transação: ou os dois, ou nenhum
        total["lotes"] += len(ids)
    return total


# --- limpeza de campos repetidos -------------------------------------------------------------------------------
# Regra do histórico: chave ausente no snapshot = igual à última leitura anterior do mesmo lote que a tem.
# Então uma cópia igual à anterior pode sair sem perder nada: o valor "efetivo" de cada leitura não muda.
CAMPOS_PESADOS = ("descricao", "fotos", "dados")

_REPETIDOS = """
    with k as (
        select l.id, e.key, e.value,
               lag(e.value) over (partition by l.lote_id, e.key order by l.id) as anterior
        from leitura l, jsonb_each(l.snapshot) e
        where {filtro} and e.key = any(%(campos)s)
    )
    select id, key, pg_column_size(value) bytes from k where anterior is not null and anterior = value
"""


def previa_repetidos(conn) -> dict[str, Any]:
    """Quanto seria removido, por campo, sem alterar nada."""
    with conn.cursor() as cur:
        cur.execute(
            f"""select key, count(*) n, coalesce(sum(bytes), 0) bytes, count(distinct id) leituras
                from ({_REPETIDOS.format(filtro='true')}) r group by key order by key""",
            {"campos": list(CAMPOS_PESADOS)},
        )
        linhas = cur.fetchall()
    return {
        "campos": {r["key"]: {"n": int(r["n"]), "bytes": int(r["bytes"])} for r in linhas},
        "bytes": sum(int(r["bytes"]) for r in linhas),
    }


def deduplicar(conn, por_lote: int = 500, vacuo_a_cada: int = 10, limite: int | None = None, avisar=None) -> dict[str, int]:
    """Tira dos snapshots os campos pesados iguais aos da leitura anterior do mesmo lote, em lotes pequenos.

    O UPDATE reescreve as linhas e o espaço antigo só volta com vacuum, então roda `vacuum leitura` a cada
    `vacuo_a_cada` lotes de lotes: o banco não incha além do limite do plano. Pode ser interrompido e repetido.
    """
    total = {"lotes": 0, "leituras": 0}
    ultimo, rodadas = 0, 0
    while limite is None or total["lotes"] < limite:
        n = por_lote if limite is None else min(por_lote, limite - total["lotes"])
        with conn.cursor() as cur:
            cur.execute(
                "select distinct lote_id from leitura where lote_id > %s order by lote_id limit %s", (ultimo, n)
            )
            ids = [r["lote_id"] for r in cur.fetchall()]
            if not ids:
                break
            cur.execute(
                f"""with rep as ({_REPETIDOS.format(filtro='l.lote_id = any(%(ids)s)')}),
                         por_leitura as (select id, array_agg(key) chaves from rep group by id)
                    update leitura le set snapshot = le.snapshot - p.chaves
                    from por_leitura p where le.id = p.id""",
                {"ids": ids, "campos": list(CAMPOS_PESADOS)},
            )
            total["leituras"] += cur.rowcount
        conn.commit()
        total["lotes"] += len(ids)
        ultimo = ids[-1]
        rodadas += 1
        if avisar:
            avisar(total)
        if rodadas % vacuo_a_cada == 0:
            _vacuo(conn)
    _vacuo(conn)
    return total


def _vacuo(conn) -> None:
    conn.commit()  # vacuum não roda dentro de transação
    anterior = conn.autocommit
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("vacuum leitura")
    finally:
        conn.autocommit = anterior
