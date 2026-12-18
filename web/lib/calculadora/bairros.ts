/**
 * Nomes de bairro. Os nossos dados vêm de fontes diferentes (Caixa sem acento e com "(distrito)", leiloeiros com
 * abreviação, números de setor...), e os portais escrevem de outro jeito. Aqui fica o casamento entre os dois.
 * Revisado em 18/12/2026 sobre os ~8.200 bairros distintos do banco.
 */

/** Sem acento, minúsculo, só letras e números, com as abreviações comuns por extenso ("Jd N Sra Auxiliadora"). */
export function normalizar(t: string): string {
  const base = t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  return base
    .replace(/\bn sra\b|\bnsra\b|\bn s\b/g, "nossa senhora")
    .split(" ")
    .map((p) => ABREVIACOES[p] ?? p)
    .join(" ");
}

const ABREVIACOES: Record<string, string> = {
  jd: "jardim", jdm: "jardim", jar: "jardim", vl: "vila", pq: "parque", parq: "parque", res: "residencial", resid: "residencial",
  st: "setor", cj: "conjunto", conj: "conjunto", lot: "loteamento", loteam: "loteamento", sta: "santa", sto: "santo",
  sra: "senhora", sr: "senhor", dr: "doutor", cel: "coronel", prof: "professor", av: "avenida", bras: "bras",
};

/** Palavras que sozinhas não identificam bairro nenhum: "Sul" existe em Águas Claras, em Taguatinga... */
const GENERICAS = new Set(["norte", "sul", "leste", "oeste", "centro", "setor", "zona", "bairro", "distrito", "area", "i", "ii", "iii", "iv", "v"]);

function semNumeroFinal(n: string): string {
  // "parque da barragem setor 11" → "parque da barragem"; "morada do sol ii" → "morada do sol"
  const r = n
    .replace(/\b(setor|etapa|secao|fase|gleba|quadra|qd|modulo)\s*[0-9]{1,3}[a-z]?$/, "")
    .replace(/\s+([0-9]{1,3}[a-z]?|i{1,3}|iv|vi{0,3})$/, "")
    .trim();
  return r.split(" ").length >= 2 || (r.length >= 5 && !GENERICAS.has(r)) ? r : n;
}

function partes(nome: string): { base: string; pai: string } {
  const m = nome.match(/^(.*?)\s*\((.*?)\)\s*$/);
  return m ? { base: m[1], pai: m[2] } : { base: nome, pai: "" };
}

/**
 * Jeitos de escrever o mesmo bairro, do mais exato ao mais frouxo.
 *  - "Sul (Aguas Claras)" é "Águas Claras Sul" nos portais: nome genérico + lugar → junta os dois.
 *  - "Freguesia (Jacarepagua)", "Novo Horizonte (Manilha)": o que está entre parênteses é distrito/localidade, e os
 *    portais costumam usar só o nome da frente.
 *  - O nome solto de um bairro genérico ("Sul") NUNCA vale: casaria com "Sul (Taguatinga)".
 */
export function variantesBairro(procurado: string): string[] {
  const { base, pai } = partes(procurado);
  const nb = normalizar(base);
  const np = normalizar(pai);
  const lista: string[] = [normalizar(procurado)];
  if (np && GENERICAS.has(nb)) lista.push(`${np} ${nb}`, `${nb} ${np}`);
  else lista.push(nb);
  if (np && !GENERICAS.has(nb) && nb !== np) lista.push(`${np} ${nb}`);
  for (const v of [...lista]) lista.push(semNumeroFinal(v));
  return [...new Set(lista.filter(Boolean))];
}

/** "Taguatinga Sul (Taguatinga)" casa com "Taguatinga Sul"; "Asa Norte" NÃO casa com "Samambaia Norte". */
export function bairroConfere(procurado: string, doAnuncio: string): boolean {
  const alvos = variantesBairro(procurado);
  if (!alvos.length) return false;
  const { base, pai } = partes(doAnuncio);
  const nb = normalizar(base);
  const np = normalizar(pai);
  const doPortal = new Set([normalizar(doAnuncio), nb, np && GENERICAS.has(nb) ? `${np} ${nb}` : "", semNumeroFinal(nb)].filter(Boolean));
  return alvos.some((a) => doPortal.has(a));
}

/** Texto para mandar no filtro de bairro do portal (com a caixa original, sem o "(distrito)" quando ele só atrapalha). */
export function bairroParaBusca(procurado: string): string {
  const { base, pai } = partes(procurado.trim());
  if (!pai) return procurado.trim();
  return GENERICAS.has(normalizar(base)) ? `${pai} ${base}` : base;
}

const TIPOS_VIA = /^(rua|r|avenida|av|alameda|travessa|tv|estrada|rodovia|rod|praca|largo|quadra|qd|conjunto|cj|lote|lt|km|beco|via|sqn|sqs|shis|qnl|qnm|ql)\b/i;

/**
 * Bairro escrito dentro do endereço, para os 2.170 imóveis sem o campo bairro:
 *   "RUA DOM AQUINO 1660 - CENTRO" → "CENTRO"        (Santander)
 *   "Avenida T-4, 995, Setor Bueno, Goiânia/GO" → "Setor Bueno"   (Biasi)
 * Sem certeza, devolve null: melhor pesquisar a cidade inteira do que um bairro errado.
 */
export function bairroDoEndereco(endereco: string | null | undefined, cidade?: string | null): string | null {
  const e = (endereco ?? "").trim();
  if (!e) return null;
  const valido = (s: string) => {
    const t = s.trim();
    if (t.length < 3 || /^\d/.test(t) || /\d{3,}/.test(t) || TIPOS_VIA.test(t)) return null;
    if (/\b(apto|apartamento|bloco|casa|lote|sala|loja|edificio|condominio)\b/i.test(t)) return null;
    if (cidade && normalizar(t) === normalizar(cidade)) return null;
    return t;
  };
  // Frase de leiloeiro: "Casa - Horto Florestal - São Paulo/SP. Rua X, 133, Horto Florestal, São Paulo/SP. Lance mínimo…"
  for (const re of [/^[^-.]+ - ([^-.]+?) - [^-.]+?\/[A-Za-z]{2}\./, /,\s*([^,.]+?),\s*[^,.]+?\/[A-Za-z]{2}\./]) {
    const m = e.match(re);
    const v = m ? valido(m[1]) : null;
    if (v) return v;
  }
  const traco = e.match(/\s-\s([^-,]+)$/);
  if (traco) {
    const v = valido(traco[1]);
    if (v) return v;
  }
  const pedacos = e.split(",").map((p) => p.trim()).filter(Boolean);
  if (pedacos.length >= 3) {
    if (/\/[A-Za-z]{2}$/.test(pedacos[pedacos.length - 1]) || (cidade && normalizar(pedacos[pedacos.length - 1]) === normalizar(cidade))) pedacos.pop();
    const v = valido(pedacos[pedacos.length - 1]);
    if (v && pedacos.length >= 2) return v;
  }
  return null;
}
