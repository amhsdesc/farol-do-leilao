// Rodar: node --experimental-strip-types --test lib/calculadora/mercadoQuintoAndar.test.ts
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, test } from "node:test";
import { buscarNoQuintoAndar, lerCasas, urlsCandidatas } from "./mercadoQuintoAndar.ts";
import { pesquisarValorMercado } from "./pesquisaMercado.ts";

// HTML real da listagem de Águas Claras (18/12/2026), reduzido aos campos que lemos.
const HTML = readFileSync(new URL("./fixtures/quintoandar-aguas-claras.html", import.meta.url), "utf8");
const FETCH_ORIGINAL = globalThis.fetch;
const sempausa = async () => {};
afterEach(() => {
  globalThis.fetch = FETCH_ORIGINAL;
  delete process.env.MERCADO_SEM_MCP;
  delete process.env.MERCADO_SEM_QUINTOANDAR;
});

function falso(respostas: Record<string, { status: number; corpo?: string }>, vistos: string[] = []) {
  globalThis.fetch = (async (url: string) => {
    vistos.push(String(url));
    const r = respostas[String(url)] ?? { status: 404 };
    return new Response(r.corpo ?? "", { status: r.status });
  }) as typeof fetch;
  return vistos;
}
const AC = "https://www.quintoandar.com.br/comprar/imovel/aguas-claras-brasilia-df-brasil";

test("lê as 24 casas do JSON da página real", () => {
  const casas = lerCasas(HTML);
  assert.equal(casas?.length, 24);
  assert.equal(casas?.[0].salePrice, 500000);
  assert.equal(lerCasas("<html>sem bloco</html>"), null);
});

test("endereços: bairro composto → nome certeiro, região-pai e cidade, sem parâmetros na URL", () => {
  const u = urlsCandidatas({ uf: "DF", cidade: "Brasília", bairro: "Sul (Aguas Claras)" }).map((x) => x.url);
  assert.equal(u[0], "https://www.quintoandar.com.br/comprar/imovel/aguas-claras-sul-brasilia-df-brasil");
  assert.equal(u[1], AC);
  assert.equal(u.at(-1), "https://www.quintoandar.com.br/comprar/imovel/brasilia-df-brasil");
  assert.ok(u.every((x) => !x.includes("?")));
});

test("Águas Claras, apartamento de ~60 m²: mediana de vários anúncios, 404 do sub-bairro é pulado", async () => {
  const vistos = falso({ [AC]: { status: 200, corpo: HTML } });
  const r = await buscarNoQuintoAndar({ uf: "DF", cidade: "Brasília", bairro: "Sul (Aguas Claras)", tipo: "apartamento", area: 60 }, { min: 40, max: 90 }, sempausa);
  assert.equal(r.ok, true);
  if (!r.ok) return;
  assert.ok(r.total >= 3, `total ${r.total}`);
  assert.ok(r.precoM2 > 6000 && r.precoM2 < 14000, `m² ${r.precoM2}`);
  assert.ok(r.amostras.every((a) => a.area >= 40 && a.area <= 90 && a.url?.includes("/imovel/")));
  assert.equal(vistos[0].includes("aguas-claras-sul"), true); // tentou o nome certeiro primeiro
  assert.equal(vistos.includes(AC), true);
});

test("403: desiste na hora, sem tentar outra página nem contornar", async () => {
  const vistos = falso({ [AC]: { status: 403 }, "https://www.quintoandar.com.br/comprar/imovel/aguas-claras-brasilia-df-brasil/": { status: 403 } });
  const r = await buscarNoQuintoAndar({ uf: "DF", cidade: "Brasília", bairro: "Águas Claras", tipo: "apartamento", area: 60 }, { min: 40, max: 90 }, sempausa);
  assert.equal(r.ok, false);
  assert.equal(vistos.length, 1);
  if (!r.ok) assert.match(r.motivo, /recusou/);
});

test("poucos anúncios na faixa (só 2): não vale, mesmo havendo a página", async () => {
  falso({ [AC]: { status: 200, corpo: HTML } });
  const r = await buscarNoQuintoAndar({ uf: "DF", cidade: "Brasília", bairro: "Águas Claras", tipo: "apartamento", area: 200 }, { min: 180, max: 230 }, sempausa);
  assert.equal(r.ok, false);
  if (!r.ok) assert.match(r.motivo, /mínimo 3/);
});

test("terreno/comercial/rural: sem cobertura, nem faz requisição", async () => {
  const vistos = falso({});
  const r = await buscarNoQuintoAndar({ uf: "DF", cidade: "Brasília", tipo: "terreno", area: 300 }, { min: 200, max: 400 }, sempausa);
  assert.equal(r.ok, false);
  assert.equal(vistos.length, 0);
});

test("integração: MCP sem anúncios suficientes → QuintoAndar responde, sem chamar a IA", async () => {
  process.env.ANTHROPIC_API_KEY = "chave-de-teste";
  let ia = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const u = String(url);
    if (u.includes("anthropic")) {
      ia++;
      return new Response("{}", { status: 500 });
    }
    if (u.includes("chavesnamao")) {
      const corpo = JSON.parse(String(init?.body));
      if (corpo.method === "initialize") return new Response(JSON.stringify({ jsonrpc: "2.0", id: 1, result: {} }), { status: 200 });
      if (corpo.method === "notifications/initialized") return new Response("", { status: 202 });
      return new Response(JSON.stringify({ jsonrpc: "2.0", id: 2, result: { content: [{ type: "text", text: JSON.stringify({ results: [] }) }] } }), { status: 200 });
    }
    return u === AC ? new Response(HTML, { status: 200 }) : new Response("", { status: 404 });
  }) as typeof fetch;
  const r = await pesquisarValorMercado({ uf: "DF", cidade: "Brasília", bairro: "Águas Claras", tipo: "apartamento", area: 60 });
  assert.equal(r.ok, true);
  if (r.ok) {
    assert.equal(r.fonte, "quintoandar");
    assert.match(r.observacao ?? "", /QuintoAndar/);
  }
  assert.equal(ia, 0);
});
