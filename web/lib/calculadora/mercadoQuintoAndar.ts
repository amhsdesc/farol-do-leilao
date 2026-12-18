/**
 * Preço de mercado por m² a partir da listagem PÚBLICA de venda do QuintoAndar (sem IA, sem login).
 *
 * Como funciona (inspecionado em 18/12/2026 com `python -m coletor inspecionar`): a página
 * /comprar/imovel/<bairro>-<cidade>-<uf>-brasil já vem com 24 anúncios em JSON dentro de <script id="__NEXT_DATA__">
 * (initialState.houses: salePrice, area, type, bedrooms, neighbourhood...). Não há API nem página de busca com filtro
 * envolvida, então não precisamos de nada que o robots.txt do site proíba (ele bloqueia só URLs com ?filters=true,
 * ?search_id= etc.; nossas URLs não têm parâmetro nenhum).
 *
 * Regras: 1 requisição por tentativa, no máximo 3 tentativas com pausa de 2 s, user-agent identificado. Se o site
 * recusar (403/429), desistimos: NUNCA tentamos contornar. Os resultados ficam guardados (por imóvel e 30 dias por região).
 * Limites: só 1ª página (24 anúncios), só residencial (apartamento e casa), e o site usa o nome da REGIÃO
 * ("Águas Claras"), não o sub-bairro ("Águas Claras Sul").
 */
import { bairroParaBusca, normalizar, variantesBairro } from "./bairros.ts";
import { MINIMO_AMOSTRAS, MINIMO_CIDADE, resumir, type AnuncioMcp, type ResultadoMcp } from "./mercadoMcp.ts";

const UA = "FarolDoLeilaoBot/0.1 (+https://faroldoleilao.com.br; agregador de leiloes; contato: contato.faroldoleilao@gmail.com)";
const PAUSA_MS = 2000;
const MAX_TENTATIVAS = 3;

/** Tipos do QuintoAndar por tipo nosso. O resto (terreno, comercial, galpão, rural) o site não lista como venda residencial. */
const TIPOS: Record<string, string[]> = {
  apartamento: ["Apartamento"],
  casa: ["Casa", "CasaCondominio"],
};

export const slug = (t: string) => normalizar(t).replace(/ /g, "-");

type Casa = {
  id?: string | number;
  salePrice?: number;
  area?: number;
  type?: string;
  forSale?: boolean;
  neighbourhood?: string;
  isPrimaryMarket?: boolean;
  address?: { address?: string };
};

/** Tira as casas do JSON da página. Devolve null se a página não tem o bloco (mudou o site ou foi bloqueio disfarçado). */
export function lerCasas(html: string): Casa[] | null {
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/);
  if (!m) return null;
  try {
    const dados = JSON.parse(m[1]);
    const casas = dados?.props?.pageProps?.initialState?.houses;
    if (!casas || typeof casas !== "object") return null;
    return Object.values(casas).filter((c): c is Casa => !!c && typeof c === "object");
  } catch {
    return null;
  }
}

/** Endereços da página a tentar, do mais específico ao mais amplo. */
export function urlsCandidatas(e: { uf: string; cidade: string; bairro?: string | null }): { url: string; escopo: "bairro" | "cidade"; nomes: string[] }[] {
  const cidade = `${slug(e.cidade)}-${e.uf.toLowerCase()}-brasil`;
  const base = "https://www.quintoandar.com.br/comprar/imovel/";
  const lista: { url: string; escopo: "bairro" | "cidade"; nomes: string[] }[] = [];
  if (e.bairro?.trim()) {
    // "Sul (Aguas Claras)" → "aguas-claras-sul"; sem o genérico, "aguas-claras" (região inteira) como última tentativa do bairro
    const pai = e.bairro.match(/\((.*?)\)\s*$/)?.[1];
    const nomes = new Set<string>([normalizar(bairroParaBusca(e.bairro)), ...(pai ? [normalizar(pai)] : []), ...variantesBairro(e.bairro)]);
    for (const n of nomes) lista.push({ url: `${base}${n.replace(/ /g, "-")}-${cidade}`, escopo: "bairro", nomes: [...nomes] });
  }
  lista.push({ url: `${base}${cidade}`, escopo: "cidade", nomes: [] });
  return lista;
}

export async function buscarNoQuintoAndar(
  e: { uf: string; cidade: string; bairro?: string | null; tipo: string; area: number },
  faixa: { min: number; max: number },
  pausa: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
): Promise<ResultadoMcp> {
  const tipos = TIPOS[e.tipo];
  if (!tipos) return { ok: false, motivo: `tipo "${e.tipo}" sem cobertura no QuintoAndar` };

  const candidatas = urlsCandidatas(e).slice(0, MAX_TENTATIVAS);
  // a de cidade sempre entra, mesmo que o bairro tenha várias variantes
  const cidadeUrl = urlsCandidatas(e).at(-1)!;
  if (!candidatas.includes(cidadeUrl)) candidatas[candidatas.length - 1] = cidadeUrl;

  const juntar = (a: string, b: string) => (a === "nenhuma página tentada" ? b : `${a}; ${b}`);
  let motivo = "nenhuma página tentada";
  for (let i = 0; i < candidatas.length; i++) {
    const { url, escopo, nomes } = candidatas[i];
    if (i > 0) await pausa(PAUSA_MS);
    try {
      const resp = await fetch(url, { headers: { "user-agent": UA, accept: "text/html" }, signal: AbortSignal.timeout(10_000), redirect: "follow" });
      if (resp.status === 403 || resp.status === 429) return { ok: false, motivo: `QuintoAndar recusou o acesso (HTTP ${resp.status}); não insistimos` };
      if (!resp.ok) {
        motivo = juntar(motivo, `QuintoAndar HTTP ${resp.status} em ${url}`);
        continue; // 404: esse nome de bairro não existe lá; tenta o próximo
      }
      const casas = lerCasas(await resp.text());
      if (!casas) {
        motivo = juntar(motivo, "página do QuintoAndar sem o bloco de dados (o site mudou?)");
        continue;
      }
      const anuncios: AnuncioMcp[] = [];
      for (const c of casas) {
        const preco = Number(c.salePrice);
        const area = Number(c.area);
        if (!c.forSale || c.isPrimaryMarket || !(preco > 0) || !(area > 0) || !tipos.includes(String(c.type))) continue;
        if (area < faixa.min || area > faixa.max) continue;
        const regiao = String(c.neighbourhood ?? "");
        if (escopo === "bairro" && !nomes.includes(normalizar(regiao))) continue; // página de bairro que trouxe vizinho
        anuncios.push({
          titulo: `${c.type} ${c.address?.address ?? ""}`.trim(),
          preco,
          area,
          precoM2: Math.round((preco / area) * 100) / 100,
          url: c.id ? `https://www.quintoandar.com.br/imovel/${c.id}/comprar` : undefined,
          bairro: regiao,
        });
      }
      const meta = escopo === "bairro" ? MINIMO_AMOSTRAS : MINIMO_CIDADE;
      if (anuncios.length < meta) {
        motivo = juntar(motivo, `só ${anuncios.length} anúncio(s) parecido(s) em ${url} (mínimo ${meta})`);
        continue;
      }
      const r = resumir(anuncios);
      if (!r || r.usados.length < meta) {
        motivo = juntar(motivo, "anúncios do QuintoAndar muito dispersos para uma mediana confiável");
        continue;
      }
      const maisParecidos = [...r.usados].sort((a, b) => Math.abs(a.area - e.area) - Math.abs(b.area - e.area)).slice(0, 6);
      return { ok: true, precoM2: r.precoM2, amostras: maisParecidos, total: r.usados.length, escopo };
    } catch (err) {
      motivo = juntar(motivo, `QuintoAndar falhou: ${err instanceof Error ? err.message : String(err)}`);
    }
  }
  return { ok: false, motivo };
}
