"""Gera coletor/coletor/dados_ref/costa_brasil.json: pontos da linha de costa do Brasil, um a cada ~1 km.

Fonte: Natural Earth 10m coastline (domínio público), https://www.naturalearthdata.com/
Usado pelo classificador de tags (praia = até 2 km do mar). A linha é generalizada: a distância é aproximada.

Uso:  python scripts/gerar_costa_brasil.py [ne_10m_coastline.geojson]
      (sem argumento baixa do GitHub do Natural Earth)
"""
import json
import math
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_coastline.geojson"
SAIDA = Path(__file__).resolve().parent.parent / "coletor" / "coletor" / "dados_ref" / "costa_brasil.json"
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = -52.0, -34.0, -34.5, 5.5  # costa do Brasil; deixa de fora Uruguai e Guianas
PASSO_GRAUS = 0.01  # ~1,1 km


def main() -> None:
    bruto = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else urllib.request.urlopen(URL, timeout=120).read().decode()
    pontos: set[tuple[float, float]] = set()
    for f in json.loads(bruto)["features"]:
        g = f["geometry"]
        linhas = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        for linha in linhas:
            for (x1, y1), (x2, y2) in zip(linha[:-1], linha[1:]):
                n = max(1, int(math.hypot(x2 - x1, y2 - y1) / PASSO_GRAUS))
                for k in range(n + 1):
                    x, y = x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n
                    if LON_MIN <= x <= LON_MAX and LAT_MIN <= y <= LAT_MAX:
                        pontos.add((round(y, 3), round(x, 3)))
    ordenados = sorted(pontos)
    SAIDA.write_text(json.dumps(ordenados, separators=(",", ":")), encoding="utf-8")
    print(f"{len(ordenados)} pontos -> {SAIDA}")


if __name__ == "__main__":
    main()
