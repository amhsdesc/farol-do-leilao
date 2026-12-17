# Migração do site da Vercel para a Cloudflare

Status: **preparada e testada no computador, nada aplicado**. O site continua na Vercel e nenhum arquivo de `web/` foi alterado.
Tudo o que a migração precisa está em `deploy/cloudflare/`. Este guia diz o que já foi provado, o que falta provar e a ordem dos passos.

## Por quê

| | Hoje (Vercel Pro) | Cloudflare Workers (pago) |
|---|---|---|
| Mensalidade | US$ 20 (inclui US$ 20 de crédito de uso) | US$ 5 mínimo |
| Uso real do site | ~US$ 1,3 por mês, coberto pelo crédito | dentro do incluído, no nosso tamanho (a confirmar com 7 dias de dados) |
| Economia estimada | | ~US$ 15 por mês (~US$ 180 por ano) |

O banco (Neon) não muda e **não há migração de dados**: os dois sites falam com o mesmo banco. Isso torna o corte e a volta atrás baratos.

## Decisão de ferramenta: OpenNext (e não vinext)

A Cloudflare hoje recomenda o **vinext** para projetos novos, mas ele está em **beta**; o **OpenNext** é o caminho para manter app existente e suporta Next 15 (o nosso).
Escolhemos o OpenNext porque já foi testado com o nosso código (abaixo). Reavaliar o vinext quando sair do beta (`npx vinext check` mostra a compatibilidade em minutos).

## O que já foi testado (Workers de verdade, no computador, Postgres local)

Rodado com `wrangler dev` (mesmo motor `workerd` da produção) sobre o build de produção:

- Build do OpenNext: **ok** (Next 15.5, App Router, 100% das rotas).
- Pacote: **~10 MB descompactado, ~2,4 MB compactado** (o que conta para o limite).
- 13 rotas conferidas (`deploy/cloudflare/smoke-test.sh`): início, busca, ficha do imóvel, termos, privacidade, login, `/fontes` (404 para quem não é administrador), imagem de compartilhamento (`/opengraph-image`), APIs, sitemap.
- **Login** (Auth.js + adaptador Postgres): entrou, criou usuário no banco e devolveu a sessão.
- **Transação no banco** (webhook do Asaas: `begin`/`commit`/`rollback`): processou e tratou o evento repetido como `repetido`.
- Tempo local: 12 a 30 ms por rota; a imagem de compartilhamento ~180 ms.

## O que muda no código (2 arquivos, um patch pronto)

`deploy/cloudflare/web-cloudflare.patch` altera só `web/lib/db.ts` e `web/auth.ts`:

- Nos Workers **não se reaproveita conexão entre requisições**. O `Pool` global dá lugar a uma conexão curta por consulta, aberta pelo Hyperdrive (que mantém as conexões reais). Na Vercel/Node continua o `Pool` de sempre, então o patch é seguro nos dois lados.
- `pool.connect()` continua existindo (as transações de `pagamentos.ts` e `celular.ts` dependem dele).
- `auth.ts` só ganha uma conversão de tipo.

`aplicar.sh` roda `git apply --check` antes: se esses arquivos mudarem antes da migração, ele avisa e o patch é refeito.

## O que NÃO foi provado (precisa de conta Cloudflare)

1. **Hyperdrive real com o Neon** (latência, SSL). Usar o host direto do Neon (sem `-pooler`), porque o Hyperdrive já faz o pool — confirmar na documentação na hora.
2. **Login com Google real.** O Google exige cadastrar o endereço de retorno. Para testar em `*.workers.dev` é preciso adicionar `https://farol-web.SEU-USUARIO.workers.dev/api/auth/callback/google` no console do Google. Com o domínio final igual ao de hoje, nada muda.
3. **Chamadas de saída** (Anthropic, Resend, WhatsApp, Asaas) a partir dos Workers. São `fetch` comuns; devem funcionar, mas não foram exercitadas.
4. **Calculadora** (`maxDuration = 60`): a pesquisa de mercado com IA pode levar até 60 s. Nos Workers o tempo de espera por rede não conta como CPU, mas é preciso testar uma pesquisa completa.
5. **Cache de 30 dias** da pesquisa de mercado (`unstable_cache`): configurado para o bucket R2 `farol-cache`; o build passou, falta ver gravar e ler no R2.
6. **Latência real** de usuário no Brasil, comparada com a Vercel (`gru1`). O Worker vai com `placement` em `aws:sa-east-1` para ficar perto do banco.
7. **Domínio:** não sabemos onde está o DNS de `faroldoleilao.com.br` (Registro.br ou Vercel). Para a Cloudflare servir o domínio, a zona precisa estar na Cloudflare (troca de servidores DNS). Verificar antes (item 0 do passo a passo).

## Variáveis e segredos

Hoje a Vercel (produção) tem: `AUTH_SECRET`, `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`, `DATABASE_URL`, `SITE_URL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_API_KEY_SITE`, `FAROL_EMAILS_ADMIN`.
O código ainda usa outras que **não estão configuradas na Vercel**: `ASAAS_*`, `WHATSAPP_*`, `RESEND_*` (ficam para o teste conjunto de cadastro e cobrança).

| Variável | Na Cloudflare | Obs. |
|---|---|---|
| `DATABASE_URL` | **sai**: vira o binding `HYPERDRIVE` | o Hyperdrive guarda a string do Neon |
| `AUTH_SECRET`, `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | segredo (`wrangler secret put`) | usar os mesmos valores de hoje, para não derrubar as sessões |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_API_KEY_SITE` | segredo | |
| `ASAAS_API_KEY`, `ASAAS_WEBHOOK_TOKEN`, `WHATSAPP_TOKEN`, `RESEND_API_KEY` | segredo | quando forem configurados |
| `FAROL_EMAILS_ADMIN`, `SITE_URL`, `ASAAS_AMBIENTE`, `ASAAS_URL`, `RESEND_REMETENTE`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_MODELO_*`, `MODELO_LLM`, `ANTHROPIC_MODELO_MERCADO`, `ENRIQUECIMENTO_MAX_CHAMADAS_DIA`, `MERCADO_SEM_MCP` | variável comum (`vars` no `wrangler.jsonc`) ou segredo | não secretas |
| `AUTH_URL` | só em teste local | em produção o `trustHost: true` resolve |
| `FAROL_MODO_TESTE` | **nunca** em produção | só no `.dev.vars` local |

Os valores secretos não se copiam pelo Claude: a Vercel não os mostra. Você precisa tê-los (cofre de senhas, Google Console, Anthropic, Asaas) para repor.

## O que muda além do código

- **Analytics:** `@vercel/analytics` não funciona fora da Vercel (envia para `/_vercel/insights`). Trocar pelo Web Analytics da Cloudflare (script próprio, sem cookies) ou remover, e ajustar o texto em `/privacidade` ("Contamos as visitas com o Vercel Web Analytics"). Como ele hoje já devolve 404, não há perda.
- **Deploys:** passa a ser pelo Workers Builds (ligado ao GitHub) ou por `npm run cf:deploy`. Versões antigas podem ser reativadas pelo painel (verificar o comando de rollback na hora).
- **Notificações:** o workflow `notificacoes.yml` roda no GitHub Actions direto no banco e **não muda**.
- **Coletor e banco:** não mudam.

## Passo a passo

**Fase 0 — Antes de tudo (você)**
- [ ] Descobrir onde está o DNS de `faroldoleilao.com.br` (Registro.br > servidores DNS) e se há e-mail/outros registros nele que precisem ser copiados.
- [ ] Criar conta na Cloudflare e assinar o plano Workers Paid (US$ 5).
- [ ] Ter à mão os valores dos segredos (tabela acima).

**Fase 1 — Infraestrutura (eu preparo comandos, você roda ou me dá acesso)**
- [ ] `wrangler login`.
- [ ] `wrangler r2 bucket create farol-cache`.
- [ ] `wrangler hyperdrive create farol --connection-string="<URL direta do Neon>"` e anotar o id.

**Fase 2 — Branch de migração (eu)**
- [ ] `git checkout -b migracao-cf && bash deploy/cloudflare/aplicar.sh` (aplica patch, copia configuração, instala o adaptador, confere os tipos).
- [ ] Trocar o id do Hyperdrive no `web/wrangler.jsonc`.
- [ ] `wrangler secret put` para cada segredo.
- [ ] `npm run cf:deploy` → endereço `*.workers.dev`. **Produção na Vercel continua intocada.**

**Fase 3 — Testes no endereço de teste**
- [ ] `bash deploy/cloudflare/smoke-test.sh https://farol-web.SEU-USUARIO.workers.dev` (13 rotas).
- [ ] Login com Google (cadastrar o endereço de retorno temporário).
- [ ] Ficha de imóvel, busca com filtros de assinante (trava no servidor), mapa.
- [ ] Calculadora com pesquisa de mercado completa (até 60 s) e conferir o cache no R2.
- [ ] Cadastro do celular com código no WhatsApp e um pagamento de teste no Asaas (junto com o teste conjunto da lista de lançamento).
- [ ] Comparar tempo de resposta com a Vercel nas mesmas rotas (10 repetições cada).
- [ ] Conferir consumo de conexões no Neon e custo do Worker depois de 2 a 3 dias.

**Critério para seguir (todos):** smoke test sem falhas; login e cobrança funcionando; tempo p95 das páginas de busca e ficha não pior que 30% sobre a Vercel; sem erro nos logs por 3 dias.

**Fase 4 — Corte**
- [ ] Baixar o TTL do DNS (ex.: 300 s) 24 h antes.
- [ ] Trocar os servidores DNS para a Cloudflare e apontar `www` e o domínio raiz para o Worker (o domínio raiz continua redirecionando para `www`, como hoje, 308).
- [ ] Atualizar `SITE_URL`, endereço de retorno do Google e URL do webhook do Asaas, se mudarem.
- [ ] Rodar o smoke test no domínio final.

**Fase 5 — Depois**
- [ ] Manter o projeto na Vercel **sem apontar o domínio**, por 14 dias, como volta atrás.
- [ ] Depois de 14 dias estáveis: cancelar o Vercel Pro e remover `@vercel/analytics`.

## Voltar atrás

Antes do corte, não há o que voltar: o domínio ainda está na Vercel.
Depois do corte: reapontar o DNS para a Vercel (propagação de ~5 min com TTL baixo). Como o banco é o mesmo, **nenhum dado se perde nem precisa ser copiado**. Sessões de login continuam válidas se `AUTH_SECRET` for o mesmo.

## Riscos

| Risco | Efeito | Mitigação |
|---|---|---|
| Ferramenta em mudança (OpenNext → vinext) | retrabalho futuro | OpenNext testado agora; reavaliar vinext fora do beta |
| Conexões: cada consulta abre conexão curta | mais latência por consulta se o Hyperdrive não ajudar | medir na fase 3; plano B: pooler do Neon sem Hyperdrive (`DATABASE_URL` como segredo — o patch já aceita) |
| Cobrança e login são o caminho crítico | perda de venda | testar na fase 3 antes de qualquer corte |
| DNS em outro lugar | corte mais longo | descobrir na fase 0 |
| Perda de recursos da Vercel (deploy de teste por PR, observabilidade) | menos conforto | Workers Builds cria versões de teste; logs no painel da Cloudflare |

## Arquivos desta pasta (`deploy/cloudflare/`)

- `wrangler.jsonc` e `open-next.config.ts`: configuração do Worker e do cache.
- `web-cloudflare.patch`: ajuste de `web/lib/db.ts` e `web/auth.ts`.
- `aplicar.sh`: aplica tudo numa branch de migração.
- `smoke-test.sh`: verificação de 13 rotas em qualquer endereço.
- `dev.vars.example`: variáveis para testar no computador.
