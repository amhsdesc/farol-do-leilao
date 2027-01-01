"""Divide as fontes em grupos de coleta paralela com duração parecida (usado pelo workflow Coleta)."""
from __future__ import annotations

import math
from statistics import median


def montar_grupos(ids: list[str], duracoes: dict[str, float], por_grupo: int = 5, maximo_por_grupo: int = 12) -> list[list[str]]:
    """A mais demorada primeiro, sempre no grupo mais leve. Fonte sem histórico conta como a mediana.
    Mesma quantidade de grupos de antes (len/por_grupo); devolve do grupo mais demorado para o mais curto."""
    if not ids:
        return []
    padrao = median(duracoes.values()) if duracoes else 1.0
    peso = {i: duracoes.get(i, padrao) for i in ids}
    n = math.ceil(len(ids) / por_grupo)
    grupos: list[list[str]] = [[] for _ in range(n)]
    totais = [0.0] * n
    for i in sorted(ids, key=lambda x: (-peso[x], x)):
        g = min((k for k in range(n) if len(grupos[k]) < maximo_por_grupo), key=lambda k: (totais[k], len(grupos[k])))
        grupos[g].append(i)
        totais[g] += peso[i]
    return [g for _, g in sorted(zip(totais, grupos), key=lambda x: -x[0]) if g]
