# Valor de mercado (pesquisa da calculadora)

Só para assinantes, na calculadora. Estima o preço por m² a partir de **anúncios de venda** (nunca de leilão).

## Ordem das fontes (para na primeira que dá pelo menos 3 anúncios)

1. **Guardado por imóvel** (`pesquisa_mercado_imovel`): um imóvel é pesquisado uma vez só. Volta na hora, sem custo e sem gastar o limite diário. A pesquisa usa os dados do imóvel no banco, não o que vem do navegador.
2. **Cache de 30 dias por região** (`unstable_cache`, chave `mercado-v5`), para pesquisas sem imóvel.
3. **Chaves na Mão** (MCP público, sem IA): o próprio site indica esse caminho para agentes em `/llms.txt`.
4. **QuintoAndar** (sem IA): página pública `/comprar/imovel/<bairro>-<cidade>-<uf>-brasil`, que já traz 24 anúncios em JSON (`__NEXT_DATA__`). Só residencial (apartamento e casa) e só a 1ª página. O site usa o nome da região ("Águas Claras"), não o sub-bairro. Se responder 403/429, desiste: nunca se contorna.
5. **IA com busca na web** (reserva, cobra tokens; até 3 buscas, por grupo de portais: ZAP/Viva Real, OLX/Imovelweb, QuintoAndar/Loft): para de ser usada depois de 2 falhas no mesmo imóvel.

**Mínimo de 3 anúncios em qualquer caminho** (5 quando o imóvel não tem bairro e a pesquisa é pela cidade). Nunca se devolve estimativa com 1 ou 2.

## Bairros (`web/lib/calculadora/bairros.ts`)

Os nomes do banco (Caixa sem acento, "Novo Horizonte (Manilha)", "Jd N Sra Auxiliadora", "Parque da Barragem Setor 11") são casados com os dos portais por variantes. "Sul (Aguas Claras)" = "Águas Claras Sul", mas nunca o "Sul" solto. 23% dos imóveis não têm bairro: quando há endereço, o bairro é tirado dele (Santander "RUA X 1660 - CENTRO", Biasi e frases de leiloeiro); sem endereço, só a pesquisa por cidade.

## OLX, ZAP, Viva Real e Imovelweb

- **ZAP, Viva Real e OLX**: o `robots.txt` bloqueia as páginas de busca e os filtros; as APIs internas que a página carrega não são públicas. Nosso código **nunca abre** essas páginas. Só a reserva com IA os cita: a ferramenta de busca da API (não o nosso robô) devolve o que o buscador indexou, e o prompt manda buscar por grupo de portais. Não há garantia de resultado: depende do que o buscador mostra com preço e área; sem 3 anúncios completos a pesquisa falha com a mensagem de sempre.
- **Imovelweb**: o `robots.txt` libera a listagem, mas o servidor responde **403 Forbidden** ao nosso robô identificado (18/12/2026). Recusa do site: não se contorna (nada de trocar user-agent nem simular navegador).
- **FipeZAP**: publica em PDF o preço médio por cidade, só como referência de cidade.

Não lemos os termos de uso do QuintoAndar sobre coleta automática (não foram achados). Volume baixo: 1 a 3 requisições por imóvel pesquisado, guardadas para sempre.

## Candidatos a novas fontes diretas (robots.txt lido em 18/12/2026, ainda não implementados)

- **Loft** (`loft.com.br/venda/...`): só bloqueia URLs com `pagina=` e `Boundary=`; listagem simples liberada, sem regra para IA. Só a 1ª página.
- **Netimóveis**: libera as listagens, bloqueia `/pesquisa/`, filtros (`precoMin=`, `areaMin=`...), ordenação e `pag=`. Só páginas de bairro/cidade sem parâmetros.
- **Wimoveis**: mesmo grupo do Imovelweb (que nos deu 403); não testado.
- Mercado Livre Imóveis e DFImóveis: o `robots.txt` não pôde ser lido; verificar à mão.
