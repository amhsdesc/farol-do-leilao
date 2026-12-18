// Não é ação de servidor: o site só chega aqui por acaoMercado.ts, que confere assinatura e limite diário.
/**
 * "Pesquisar valor de mercado": calcula o preço por m² de ANÚNCIOS de venda parecidos na região (nunca dos
 * editais, que é justamente o que queremos comparar). Ordem, da mais barata para a mais cara:
 *  1) cache de 30 dias (custo zero);
 *  2) servidor MCP público do Chaves na Mão, sem IA (custo zero em tokens), se houver anúncios suficientes DO
 *     BAIRRO pedido (ou da cidade, quando não há bairro);
 *  3) só então a API da Anthropic com busca na web (poucos centavos por pesquisa).
 */
import { buscarNoChaves, MINIMO_AMOSTRAS, pareceLeilao } from "./mercadoMcp.ts";
import { buscarNoQuintoAndar } from "./mercadoQuintoAndar.ts";

export type EntradaPesquisaMercado = {
  uf: string;
  cidade: string;
  bairro?: string | null;
  tipo: string; // apartamento | casa | terreno | comercial | galpao | rural | ...
  area: number;
  quartos?: number | null;
};

export type AmostraMercado = {
  titulo: string;
  preco: number;
  area: number;
  precoM2: number;
  url?: string;
};

export type ResultadoPesquisaMercado =
  | { ok: true; precoM2Medio: number; amostras: AmostraMercado[]; observacao?: string; fonte?: "chaves-na-mao" | "quintoandar" | "ia"; guardadaEm?: string }
  | { ok: false; erro: string };

const TIPOS_BUSCA: Record<string, string> = {
  apartamento: "apartamento",
  casa: "casa",
  terreno: "terreno",
  comercial: "imóvel comercial/sala/loja",
  galpao: "galpão",
  rural: "imóvel rural/chácara/fazenda",
  vaga: "vaga de garagem",
  outros: "imóvel",
};

export async function mercadoConfigurado() {
  return true; // o caminho sem IA (MCP) não precisa de chave; a IA só entra como reserva, se houver chave
}

function extrairJson(texto: string): unknown {
  const candidatos: string[] = [];
  for (const m of texto.matchAll(/```(?:json)?\s*([\s\S]*?)```/gi)) candidatos.push(m[1]);
  const ini = texto.indexOf("{");
  const fim = texto.lastIndexOf("}");
  if (ini >= 0 && fim > ini) candidatos.push(texto.slice(ini, fim + 1));
  // o último bloco costuma ser o resultado final (antes dele o modelo pode ter "pensado em voz alta")
  for (const c of candidatos.reverse()) {
    try {
      return JSON.parse(c);
    } catch {
      /* tenta o próximo */
    }
  }
  throw new Error("resposta sem JSON válido");
}

/**
 * Resposta cortada no meio (stop_reason=max_tokens): o JSON não fecha, mas os anúncios já escritos estão inteiros.
 * Aproveita cada anúncio completo (com preço e área) em vez de jogar fora uma pesquisa já paga.
 */
export function recuperarAmostras(texto: string): unknown[] {
  const achados: unknown[] = [];
  for (const m of texto.matchAll(/\{[^{}]*\}/g)) {
    try {
      const o = JSON.parse(m[0]) as Record<string, unknown>;
      if (typeof o.preco === "number" && typeof o.area === "number" && o.area > 0) achados.push(o);
    } catch {
      /* objeto incompleto: ignora */
    }
  }
  return achados;
}

type RespostaMercado = { amostras?: unknown[]; precoM2Medio?: number; observacao?: string };

class FalhaDefinitiva extends Error {}

async function perguntar(prompt: string): Promise<{ texto: string; parou: string | undefined }> {
  type Bloco = { type: string; text?: string };
  const mensagens: { role: string; content: unknown }[] = [{ role: "user", content: prompt }];
  let texto = "";
  let parou: string | undefined;
  // "pause_turn": a busca na web é longa e a API devolve a vez; basta reenviar o que veio para ela continuar (no máx. 2 vezes)
  for (let volta = 0; volta < 3; volta++) {
    const resp = await fetch("https://api.anthropic.com/v1/messages", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-api-key": process.env.ANTHROPIC_API_KEY!,
        "anthropic-version": "2023-06-01",
      },
      body: JSON.stringify({
        model: process.env.ANTHROPIC_MODELO_MERCADO || process.env.MODELO_LLM || "claude-haiku-5-5",
        // 4.000 ainda faltava em produção (18/12/2026: o raciocínio + 2 buscas consumiam tudo antes do JSON fechar)
        max_tokens: 8000,
        tools: [{ type: "web_search_20250305", name: "web_search", max_uses: 3 }],
        messages: mensagens,
      }),
      signal: AbortSignal.timeout(50_000),
    });
    if (!resp.ok) {
      const corpo = (await resp.text().catch(() => "")).slice(0, 300);
      console.error(`[mercado] Anthropic respondeu ${resp.status}: ${corpo}`);
      if (resp.status === 429 || resp.status >= 500) throw new Error(`HTTP ${resp.status}`);
      throw new FalhaDefinitiva(`HTTP ${resp.status}`);
    }
    const dados = await resp.json();
    const blocos: Bloco[] = dados.content ?? [];
    parou = dados.stop_reason;
    console.info(
      `[mercado] resposta: stop_reason=${parou} blocos=${blocos.map((b) => b.type).join(",")} tokens=${dados.usage?.input_tokens ?? "?"}/${dados.usage?.output_tokens ?? "?"}`,
    );
    texto += blocos.filter((b) => b.type === "text").map((b) => b.text ?? "").join("\n");
    if (parou !== "pause_turn") break;
    mensagens.push({ role: "assistant", content: blocos });
  }
  return { texto, parou };
}

// faixas largas: mais pesquisas caem na mesma faixa e reaproveitam o resultado guardado
const LIMITES_AREA = [0, 40, 60, 90, 130, 200, 400, 1000, 5000, Infinity];

/** Agrupa áreas parecidas na mesma faixa: pesquisas de imóveis de tamanho próximo reaproveitam o mesmo resultado. */
function faixaDeArea(area: number): { min: number; max: number } {
  const i = LIMITES_AREA.findIndex((lim, k) => area >= lim && area < LIMITES_AREA[k + 1]);
  const min = LIMITES_AREA[Math.max(i, 0)];
  const max = LIMITES_AREA[Math.max(i, 0) + 1];
  return { min: Math.max(Math.round(min * 0.85), 10), max: Number.isFinite(max) ? Math.round(max * 1.15) : Math.round(min * 2) };
}

function normalizarChave(t: string): string {
  return t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim().replace(/\s+/g, "-");
}

class NaoGuardar extends Error {
  resultado: ResultadoPesquisaMercado;
  constructor(resultado: ResultadoPesquisaMercado) {
    super("resultado não guardado");
    this.resultado = resultado;
  }
}

const TRINTA_DIAS = 30 * 24 * 3600;

async function comCache(chave: string[], buscar: () => Promise<ResultadoPesquisaMercado>): Promise<ResultadoPesquisaMercado> {
  let unstable_cache: typeof import("next/cache").unstable_cache;
  try {
    ({ unstable_cache } = await import("next/cache"));
  } catch {
    return buscar(); // fora do Next (testes): sem cache
  }
  try {
    return await unstable_cache(
      async () => {
        const r = await buscar();
        if (!r.ok) throw new NaoGuardar(r); // lançar impede que a falha vire "resposta guardada"
        return r;
      },
      ["mercado-v5", ...chave],
      { revalidate: TRINTA_DIAS },
    )();
  } catch (err) {
    if (err instanceof NaoGuardar) return err.resultado;
    if (err instanceof Error && /incrementalCache|static generation store/i.test(err.message)) return buscar();
    throw err;
  }
}

export type OpcoesPesquisaMercado = { semIA?: boolean };

export async function pesquisarValorMercado(e: EntradaPesquisaMercado, opcoes: OpcoesPesquisaMercado = {}): Promise<ResultadoPesquisaMercado> {
  if (!e.uf || !e.cidade || !e.area || e.area <= 0) {
    return { ok: false, erro: "Informe estado, cidade e área do imóvel para pesquisar." };
  }

  const tipoBusca = TIPOS_BUSCA[e.tipo] ?? "imóvel";
  const local = [e.bairro, e.cidade, e.uf].filter(Boolean).join(", ");
  const faixa = faixaDeArea(e.area);

  const quartos = e.quartos ? ` e cerca de ${e.quartos} quarto(s)` : "";
  // Roteiro por portal: cada busca mira um grupo de portais, para a IA não gastar as buscas num site só.
  // A leitura é da própria ferramenta de busca da API; o nosso código nunca abre esses sites.
  const prompt = `Reúna anúncios de VENDA de ${tipoBusca} em ${local}, Brasil, com ${faixa.min} a ${faixa.max} m²${quartos}.
Faça até 3 buscas, uma por grupo de portais, nesta ordem, e pare quando tiver 5 anúncios completos (mínimo 3):
1) ZAP Imóveis e Viva Real: ${tipoBusca} à venda ${local} zapimoveis.com.br vivareal.com.br
2) OLX e Imovelweb: ${tipoBusca} à venda ${local} olx.com.br imovelweb.com.br
3) QuintoAndar ou Loft: só se as anteriores não fecharem 3 anúncios.
Só vale anúncio com preço e área (m²) legíveis no resultado da busca, sem abrir nem adivinhar nada; anúncio sem um dos dois, ignore. Ignore aluguel, leilão, venda direta de banco, anúncios repetidos (mesmo imóvel em dois portais conta uma vez) e valores fora do padrão.
Não explique nem comente o que está fazendo. Responda SÓ com este JSON, sem texto antes ou depois (título com até 6 palavras, "url" é o link do anúncio):
\`\`\`json
{"amostras":[{"titulo":"...","preco":0,"area":0,"url":"https://..."}],"observacao":"opcional, 1 frase curta"}
\`\`\``;

  // Resultados bons ficam guardados por 30 dias: o preço por m² de uma região muda devagar,
  // e cada pesquisa nova custa uma chamada com busca na web (a parte cara). Falhas nunca são guardadas.
  const chave = [e.uf, normalizarChave(e.cidade), normalizarChave(e.bairro ?? ""), e.tipo, `${faixa.min}-${faixa.max}`, String(e.quartos ?? "")];
  return comCache(chave, async () => {
    // 1º: caminho sem IA. Só aceita se tiver anúncios suficientes do bairro pedido.
    const mcp = process.env.MERCADO_SEM_MCP === "1" ? ({ ok: false, motivo: "desligado por MERCADO_SEM_MCP=1" } as const) : await buscarNoChaves(e, faixa);
    if (mcp.ok) {
      return {
        ok: true,
        precoM2Medio: mcp.precoM2,
        fonte: "chaves-na-mao",
        amostras: mcp.amostras.map((a) => ({ titulo: a.titulo, preco: a.preco, area: a.area, precoM2: a.precoM2, url: a.url })),
        observacao: `Mediana de ${mcp.total} anúncios de venda ${mcp.escopo === "bairro" ? `no bairro ${e.bairro}` : `em ${e.cidade}`} (Chaves na Mão, preços pedidos).`,
      } satisfies ResultadoPesquisaMercado;
    }
    console.info(`[mercado] sem IA insuficiente: ${mcp.motivo}`);
    // 2º: listagem pública do QuintoAndar (também sem IA). Se o site recusar, desistimos sem contornar.
    if (process.env.MERCADO_SEM_QUINTOANDAR !== "1") {
      const qa = await buscarNoQuintoAndar(e, faixa);
      if (qa.ok) {
        return {
          ok: true,
          precoM2Medio: qa.precoM2,
          fonte: "quintoandar",
          amostras: qa.amostras.map((a) => ({ titulo: a.titulo, preco: a.preco, area: a.area, precoM2: a.precoM2, url: a.url })),
          observacao: `Mediana de ${qa.total} anúncios de venda ${qa.escopo === "bairro" ? `na região de ${e.bairro}` : `em ${e.cidade}`} (QuintoAndar, preços pedidos; o site não separa sub-bairros).`,
        } satisfies ResultadoPesquisaMercado;
      }
      console.info(`[mercado] QuintoAndar insuficiente: ${qa.motivo}`);
    }
    // 3º: reserva com IA, só se houver chave configurada.
    if (!process.env.ANTHROPIC_API_KEY || opcoes.semIA) {
      return { ok: false, erro: "Não há anúncios suficientes para estimar o preço por m² dessa região. Preencha o m² à mão, olhando anúncios do bairro." } satisfies ResultadoPesquisaMercado;
    }
    const r = await buscarNaWeb(prompt);
    return r.ok ? { ...r, fonte: "ia" as const } : r;
  });
}

async function buscarNaWeb(prompt: string): Promise<ResultadoPesquisaMercado> {
  try {
    let texto = "";
    let json: RespostaMercado | null = null;
    let timeout = false;
    let paradaPorTamanho = false;
    // 2ª tentativa só quando a 1ª falhou ANTES de gastar tokens (API sobrecarregada, rede). Resposta ilegível ou
    // demora não são repetidas: uma nova busca na web custaria tudo de novo.
    for (let tentativa = 1; tentativa <= 2 && !json; tentativa++) {
      try {
        const r = await perguntar(prompt);
        texto = r.texto;
        if (!texto.trim()) {
          console.error(`[mercado] resposta sem texto (stop_reason=${r.parou})`);
          paradaPorTamanho = r.parou === "max_tokens";
          break;
        }
        json = extrairJson(texto) as RespostaMercado;
      } catch (err) {
        timeout = err instanceof Error && err.name === "TimeoutError";
        console.error(`[mercado] tentativa ${tentativa} falhou:`, err instanceof Error ? err.message : err, "| início da resposta:", texto.slice(0, 200));
        const antesDeGastar = err instanceof Error && (/^HTTP (429|5\d\d)$/.test(err.message) || err.name === "TypeError");
        if (err instanceof FalhaDefinitiva || !antesDeGastar) break;
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
    if (!json && texto.trim()) {
      const parciais = recuperarAmostras(texto);
      if (parciais.length >= MINIMO_AMOSTRAS) {
        console.info(`[mercado] resposta cortada: aproveitei ${parciais.length} anúncios completos`);
        json = { amostras: parciais, observacao: "Resposta parcial: poucos anúncios, confira o valor." };
      }
    }
    if (!json) {
      return {
        ok: false,
        erro: timeout
          ? "A pesquisa demorou demais. Tente de novo; costuma funcionar na segunda vez."
          : texto.trim()
            ? "A pesquisa voltou num formato que não consegui ler. Tente de novo."
            : paradaPorTamanho
              ? "A pesquisa ficou longa demais e foi cortada. Tente de novo; costuma funcionar na segunda vez."
              : "Não consegui pesquisar agora. Tente de novo em instantes.",
      };
    }

    const vistas = new Set<string>();
    const amostras: AmostraMercado[] = (json.amostras ?? [])
      .map((a) => a as Record<string, unknown>)
      .filter((a) => {
        const chave = typeof a.url === "string" ? a.url.split("?")[0] : `${a.preco}|${a.area}`;
        if (vistas.has(chave)) return false;
        vistas.add(chave);
        return true;
      })
      .filter((a) => typeof a.preco === "number" && typeof a.area === "number" && a.area > 0 && !pareceLeilao(`${a.titulo} ${a.url}`))
      .map((a) => ({
        titulo: String(a.titulo ?? "Anúncio"),
        preco: Number(a.preco),
        area: Number(a.area),
        precoM2: typeof a.precoM2 === "number" ? a.precoM2 : Math.round((Number(a.preco) / Number(a.area)) * 100) / 100,
        url: typeof a.url === "string" ? a.url : undefined,
      }));
    const precoM2Medio =
      typeof json.precoM2Medio === "number" && json.precoM2Medio > 0
        ? Math.round(json.precoM2Medio * 100) / 100
        : amostras.length
          ? Math.round((amostras.reduce((s, a) => s + a.precoM2, 0) / amostras.length) * 100) / 100
          : 0;

    // Um ou dois anúncios não são estimativa: são coincidência. Exige o mínimo, como o caminho sem IA.
    if (!precoM2Medio || amostras.length < MINIMO_AMOSTRAS) {
      return { ok: false, erro: `Encontrei menos de ${MINIMO_AMOSTRAS} anúncios parecidos, pouco para estimar um preço por m². Preencha o m² à mão ou tente outro bairro.` };
    }
    return { ok: true, precoM2Medio, amostras, observacao: typeof json.observacao === "string" ? json.observacao : undefined };
  } catch (err) {
    console.error("[mercado] erro inesperado:", err);
    return { ok: false, erro: "Não consegui pesquisar agora. Tente de novo em instantes." };
  }
}
