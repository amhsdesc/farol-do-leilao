# Listas da Caixa

A Caixa recusa o nosso robô (erro 403) e não contornamos o bloqueio. A lista é pública e abre no navegador:

1. Abra https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp , escolha o estado **Geral** e baixe.
2. Abra https://github.com/amhsdesc/farol-do-leilao/upload/master/listas-caixa , arraste o arquivo e clique em **Commit changes**.

Pronto: o GitHub importa sozinho (workflow **Importar Caixa**) e o site é atualizado ao final.

- Vale a lista nacional (`Lista_imoveis_geral.csv`) ou a de um estado (`Lista_imoveis_SP.csv`).
- Só conta arquivo enviado nas últimas 48 h, para lista velha nunca tirar imóvel do ar.
- Repita quantas vezes quiser; uma ou duas vezes por semana já mantém a base viva.
