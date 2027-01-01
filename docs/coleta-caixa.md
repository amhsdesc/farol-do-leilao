# Coleta da Caixa

A Caixa responde **403** aos servidores do GitHub Actions. A lista abre normalmente de um computador no Brasil.
Não contornamos o bloqueio (nada de disfarçar o robô): rodamos de outra máquina e pedimos liberação.

## Como atualizar hoje: enviar a lista (sem computador ligado)
Passo a passo em [`listas-caixa/README.md`](../listas-caixa/README.md): baixar a lista **Geral** no navegador e enviar
pelo GitHub. O workflow **Importar Caixa** grava tudo sem fazer nenhum pedido ao site da Caixa.
Imóveis novos entram sem os dados da página de detalhe (FGTS, praças, fotos) até haver acesso liberado.

## Alternativa automática: uma máquina no Brasil
Atalho: `scripts\instalar-coleta-local.ps1` faz os passos 1 a 5 abaixo (e testa Caixa e Superbid). Depois, só o passo 6.

Só funciona se o robô não for recusado nessa conexão. Teste com `.\scripts\testar-caixa.ps1`; com `HTTP 200`:
1. Instale Python 3.11+ e Git, e clone o repositório.
2. Na raiz: `python -m venv .venv` e `.venv\Scripts\pip install -e coletor`
3. Copie `.env.example` para `.env` e preencha `DATABASE_URL` (a do Neon) e `CONTATO_EMAIL`.
4. `.\scripts\coletar-caixa.ps1` (primeira vez, à mão) e confira `dados\coleta-caixa.log`.
5. `.\scripts\agendar-caixa.ps1`
6. No GitHub: Settings > Secrets and variables > Actions > Variables > `CAIXA_FORA_DO_GITHUB` = `1`.

Releitura noturna: rode `.\scripts\agendar-caixa.ps1` de novo para criar a tarefa "Farol - releitura Caixa" (23h).
Enquanto ela rodar com sucesso (pelo menos a cada 48 h), a coleta principal lê só fichas novas ou com preço alterado.

Detalhes atrasados: a coleta lê ~600 s de detalhes por UF por rodada. Para UFs com milhares de fichas sem detalhe (ex.: RJ),
acrescente ao `.env` a linha `FAROL_CAIXA_EXTRA=caixa-rj`: depois das 27 UFs o script faz uma passada extra só nelas, com 40 min de detalhes.
Apague a linha quando o detalhe estiver completo.

Não registre essa máquina como "self-hosted runner": o repositório é público e qualquer pull request poderia rodar código nela.

## Pedido formal (enviar à Ouvidoria / canal de imóveis da Caixa)
Assunto: Acesso automatizado à lista pública de imóveis à venda

Olá,
mantenho o Farol do Leilão (faroldoleilao.com.br), que divulga imóveis à venda e leva o interessado à página oficial.
Uso a lista pública "Lista completa de imóveis", com robô identificado e no máximo um acesso a cada 2 segundos.
Nossos servidores recebem erro 403. Vocês podem liberar esse acesso ou indicar o canal correto para integração?
Obrigado,
Farol do Leilão — contato.faroldoleilao@gmail.com

## Outras fontes que só respondem da sua conexão (Sicoob)

Algumas fontes bloqueiam os servidores do GitHub (datacenter) mas respondem normalmente da conexão de casa/escritório; hoje é o caso do Sicoob (`sicoob-imoveis`, 403 no GitHub). Para coletá-las por aqui junto com a Caixa, acrescente ao `.env` da pasta `farol-coleta` uma linha como:

```
FAROL_LOCAL_FONTES=sicoob-imoveis
```

(ids separados por espaço ou vírgula). O script `coletar-caixa.ps1` roda essas fontes depois da Caixa e antes de geocodificar.

### Fontes marcadas com `coleta: local`

Em 11/12/2026 mais de 50 sites (Sicoob, Santander, Grupo Lance e vários leiloeiros atrás do Cloudflare) passaram a responder 403 aos servidores do GitHub, mas abrem normalmente de uma conexão comum. Essas fontes têm `coleta: local` no YAML: o workflow do GitHub as ignora e o `coletar-caixa.ps1` roda todas com `python -m coletor coletar --locais` depois da Caixa (teto de 90 min). Para devolver uma fonte ao GitHub, basta apagar a linha `coleta: local`.

Atenção: as que não têm leitor sem IA (fontes `automatico` que não casam com nenhum preset) precisam de `ANTHROPIC_API_KEY` no `.env` da pasta `farol-coleta`; sem a chave, aparecem como erro na lista, sem estragar nada. A chave é a mesma dos segredos do GitHub e fica só nesse arquivo.

## Santander e Sicoob: sites que recusam robôs identificados

Em 14/12/2026 testamos, do computador da coleta local, três formas de ler as APIs do Santander e do Sicoob: com o nosso
cliente HTTP, com `curl` puro e com um Chromium (Playwright) com o nosso User-Agent identificado. Todas recusam
(403 ou `net::ERR_FAILED`; no Santander, a própria página inicial devolve "Access Denied" da Akamai). Só um navegador
que se apresenta como um Chrome comum passa, e o Farol não se disfarça: a regra 4 do projeto é coletar identificado.
O caminho definitivo é pedir ao Santander e ao Sicoob que liberem o nosso robô (`FarolDoLeilaoBot`) ou indiquem uma lista oficial.

- **Santander:** entra pela planilha que o próprio site oferece ao visitante (botão "Exportar planilha"), fonte
  `tipo: planilha` com `coleta: manual` (nenhuma coleta automática a roda). Para atualizar, baixe a planilha e rode,
  em `farol-coleta\coletor`: `python -m coletor coletar santander-imoveis --arquivo $env:USERPROFILE\Downloads\imoveis.xlsx`
  (precisa de `pip install openpyxl`). O código da planilha é o `dossierNumber` da API, então o histórico não se perde se um dia
  a API for liberada. A planilha não traz o link do imóvel nem o valor de avaliação.
  **Rotina diária:** uma tarefa agendada abre o site no navegador do app do Claude e clica em "Exportar planilha"; a pessoa salva o
  arquivo em Downloads. O `scripts/importar-santander.ps1` (chamado no fim do `coletar-caixa.ps1`) importa o `imoveis*.xlsx` mais novo
  e apaga as cópias antigas; sem planilha nova, não faz nada.
- **Sicoob:** continua com `requisicao.abrir_pagina` (lê a API de dentro de um Chromium identificado). Hoje falha e volta
  "parcial", sem apagar nenhum lote; funciona se o Sicoob liberar o robô.

A opção `abrir_pagina` do `json_api` fica disponível para sites que aceitem um navegador identificado: o coletor abre a
página pública num Chromium, com o nosso User-Agent, respeitando o robots.txt, e lê a API de dentro dela
(`python -m playwright install chromium`).
