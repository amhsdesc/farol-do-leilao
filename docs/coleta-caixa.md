# Coleta da Caixa

A Caixa responde **403** aos servidores do GitHub Actions. A lista abre normalmente de um computador no Brasil.
Não contornamos o bloqueio (nada de disfarçar o robô): rodamos de outra máquina e pedimos liberação.

## 1. Testar o robô nesta conexão
    .\scripts\testar-caixa.ps1
`HTTP 200` nas duas linhas: siga para o passo 2. `HTTP 403`: vá para o plano B.

## 2. Ligar a coleta na máquina
1. Instale Python 3.11+ e Git, e clone o repositório.
2. Na raiz: `python -m venv .venv` e `.venv\Scripts\pip install -e coletor`
3. Copie `.env.example` para `.env` e preencha `DATABASE_URL` (a do Neon) e `CONTATO_EMAIL`.
4. `.\scripts\coletar-caixa.ps1` (primeira vez, à mão) e confira `dados\coleta-caixa.log`.
5. `.\scripts\agendar-caixa.ps1`
6. No GitHub: Settings > Secrets and variables > Actions > Variables > `CAIXA_FORA_DO_GITHUB` = `1`.

Não registre essa máquina como "self-hosted runner": o repositório é público e qualquer pull request poderia rodar código nela.

## Plano B: robô recusado também no Brasil
Baixe as listas no navegador em https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp ,
guarde em uma pasta e ponha no `.env`: `CAIXA_PASTA_CSV=C:\caminho\da\pasta`.
Arquivos com mais de 48 h são ignorados. As páginas de detalhe continuam dependendo da liberação.

## Pedido formal (enviar à Ouvidoria / canal de imóveis da Caixa)
Assunto: Acesso automatizado à lista pública de imóveis à venda

Olá,
mantenho o Farol do Leilão (faroldoleilao.com.br), que divulga imóveis à venda e leva o interessado à página oficial.
Uso a lista pública "Lista completa de imóveis", com robô identificado e no máximo um acesso a cada 2 segundos.
Nossos servidores recebem erro 403. Vocês podem liberar esse acesso ou indicar o canal correto para integração?
Obrigado,
Farol do Leilão — contato.faroldoleilao@gmail.com
