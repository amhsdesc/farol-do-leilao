# Como adicionar uma fonte

A meta é cobrir o máximo de leiloeiros sem que cada site novo vire um projeto. O caminho é sempre o mesmo:
**catálogo → inspeção → YAML → teste → coleta**.

## 1. Catálogo: saber quem existe

Veja [catalogo.md](catalogo.md). Em resumo: importe as listas oficiais das juntas, rode `catalogo verificar` e
`catalogo criar-fontes`. Cada leiloeiro validado que faz imóveis ganha uma fonte automática no mesmo dia.
Este guia é para o passo seguinte: melhorar uma fonte específica.

## 2. Inspeção: decidir o tipo de adaptador

```
python -m coletor inspecionar https://www.leiloeiro.com.br/imoveis
```

O comando abre a página num navegador, e mostra:

- **Plataforma** reconhecida (se houver). Se já existir modelo em `fontes/plataformas/`, a fonte nova é um
  YAML de 5 linhas com `herda:`.
- **Respostas JSON** que a página carregou, ordenadas pela cara de "lista de lotes". Se aparecer uma boa
  candidata, use `json_api`: é o tipo mais estável e barato.
- **Links de lote** encontrados, úteis para o `padrao_link_lote` do tipo automático.

As amostras ficam em `dados/inspecao/<domínio>/`.

## 3. Escolher o tipo

| Situação | Tipo | Esforço |
|---|---|---|
| A página carrega os lotes de uma API JSON | `json_api` | 15–30 min, muito estável |
| HTML com cards e página de detalhe estáveis | `seletores` | 30–60 min |
| Site pequeno, layout confuso, poucos lotes | `automatico` | 2 min; custo de IA por página nova |
| Várias fontes na mesma plataforma | modelo em `plataformas/` + `herda:` | 1 hora no 1º, 2 min nos demais |

Regra prática: comece todo site novo como `automatico` (`nova-fonte`) para ter cobertura no mesmo dia, e
migre para `json_api` ou `seletores` os que tiverem mais de ~50 lotes, porque aí o custo de IA começa a pesar.

## 4. Escrever o YAML

Modelos comentados em `fontes/leiloeiros/_exemplo_seletores.yaml` e `_exemplo_json_api.yaml`.
A sintaxe dos campos (`rotulo`, `texto_regex`, `css@attr`, `json`) está no topo de
`coletor/coletor/adaptadores/extracao.py`.

Dicas:
- `rotulo` resolve a maioria dos campos em sites de leiloeiro ("Avaliação:", "Endereço:").
- Deixe de fora o que o site não informa. Nunca preencha ocupação por padrão.
- `padroes: {uf: DF}` preenche a UF quando o site é de um estado só.

## 4b. Completar com a página de cada lote (`detalhe_pagina`)

Quando a listagem não traz área, matrícula, ocupação, edital, processo ou fotos mas a página do lote traz, acrescente ao YAML da
fonte (qualquer tipo de adaptador) um bloco `detalhe_pagina` (`coletor/detalhe_pagina.py`, sem IA):

```yaml
detalhe_pagina:
  max_por_execucao: 150   # páginas lidas por rodada; o resto fica para as próximas (cache em pagina_cache, chave pg:<url>)
  max_segundos: 900
  cache_dias: 30
  campos:                 # mesma linguagem do Extrator: css/attr/regex, texto_regex, ld_json, json (+ modelo, modelo_cada, unico)
    matricula: {texto_regex: "matr[íi]cula n[ºo]\\s*([\\d.]*\\d)"}
```

Só preenche o que a listagem deixou vazio. Para páginas que embutem JSON (Inertia/Nuxt) use `formato: json_em_atributo`.
Regras: ocupação só com frase que afirma ("imóvel encontra-se ocupado"; "área ocupada pelo Banco" não vale);
`unico: true` descarta número de processo ambíguo; o edital vai para `edital_url` e só é servido por `/ir/<lote>`.
Se o site recusar (403/429) ou o robots.txt não permitir, a fonte para de ler páginas; nada é contornado.

## 5. Testar

```
python -m coletor coletar id-da-fonte
python -m coletor fontes
```

Confira no site (`/fontes` e a busca) se os lotes apareceram com preço, praça e local. Para fontes com
volume relevante, salve uma página real em `coletor/tests/fixtures/` e escreva um teste como os de
`tests/test_adaptadores.py`: é o que avisa quando o site mudar de layout.

## Proteções que já existem

- Um lote só é marcado como removido se a coleta terminou sem erro e leu pelo menos 50% dos lotes ativos
  anteriores da fonte. Coletor quebrado não apaga a base.
- O mesmo imóvel em várias fontes vira uma ficha só (matrícula + cartório, número Caixa, ou endereço + área).
- Toda mudança de preço, praça ou status fica registrada em `leitura`.
