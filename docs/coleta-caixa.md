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
