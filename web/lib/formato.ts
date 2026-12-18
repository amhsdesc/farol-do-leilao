const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const pct = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 0 });
const dataHora = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "America/Sao_Paulo",
});
const data = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo" });

export const reais = (v: number | null | undefined) => (v == null ? "—" : brl.format(v));
export const porcento = (v: number | null | undefined) => (v == null ? "—" : pct.format(v));
export const quando = (v: string | Date | null | undefined) => (v ? dataHora.format(new Date(v)) : "—");
export const diaMes = (v: string | Date | null | undefined) => (v ? data.format(new Date(v)) : "—");
export const area = (v: number | null | undefined) =>
  v == null ? null : `${v.toLocaleString("pt-BR", { maximumFractionDigits: 0 })} m²`;

// "+70.000": arredonda para baixo de 5 em 5 mil, para a frase nunca prometer mais do que existe.
// Abaixo de 5 mil mostra o número exato (não dá para dizer "+0").
export const maisDe = (n: number, passo = 5000) => {
  const piso = Math.floor(n / passo) * passo;
  return piso > 0 ? `+${piso.toLocaleString("pt-BR")}` : n.toLocaleString("pt-BR");
};

export const TIPOS: Record<string, string> = {
  apartamento: "Apartamento",
  casa: "Casa",
  terreno: "Terreno",
  rural: "Rural",
  comercial: "Comercial",
  galpao: "Galpão",
  vaga: "Vaga de garagem",
  outros: "Outros",
};

export const TAGS: Record<string, { rotulo: string; ajuda: string }> = {
  airbnb: { rotulo: "Airbnb", ajuda: "Apartamento ou casa compacta onde há procura por temporada" },
  praia: { rotulo: "Praia", ajuda: "Perto do mar: até 2 km pela coordenada, bairro de orla ou anúncio de frente para o mar" },
  litoral: { rotulo: "Cidade litorânea", ajuda: "O imóvel está em cidade de praia, mas não conseguimos confirmar que fica perto do mar" },
  turistico: { rotulo: "Turístico", ajuda: "Cidade de destino turístico" },
  universitario: { rotulo: "Universitário", ajuda: "Perto de um campus: até 2 km (1,2 km quando só sabemos o bairro)" },
};

export const MODALIDADES: Record<string, string> = {
  judicial: "Judicial",
  extrajudicial: "Extrajudicial",
  venda_direta: "Venda direta",
  licitacao: "Licitação",
  outros: "Outros",
};

export const OCUPACAO: Record<string, { rotulo: string; classe: string }> = {
  ocupado: { rotulo: "Ocupado", classe: "chip-ruim" },
  desocupado: { rotulo: "Desocupado", classe: "chip-bom" },
  nao_informado: { rotulo: "Ocupação não informada", classe: "chip-aviso" },
};

export function proximaPraca(i: { praca_atual: number | null; data_praca1: string | null; data_praca2: string | null }) {
  const d = i.praca_atual === 2 ? i.data_praca2 : i.data_praca1 ?? i.data_praca2;
  if (!d) return i.praca_atual ? `${i.praca_atual}ª praça` : null;
  return `${i.praca_atual ?? 1}ª praça ${diaMes(d)}`;
}
