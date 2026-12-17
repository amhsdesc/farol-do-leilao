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
