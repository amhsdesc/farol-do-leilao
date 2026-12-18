// Rodar: node --experimental-strip-types --test lib/calculadora/bairros.test.ts
import assert from "node:assert/strict";
import { test } from "node:test";
import { bairroConfere, bairroDoEndereco, bairroParaBusca, normalizar, variantesBairro } from "./bairros.ts";

test("abreviações por extenso e sem acento", () => {
  assert.equal(normalizar("Jd N Sra Auxiliadora"), "jardim nossa senhora auxiliadora");
  assert.equal(normalizar("Vl. Isabel"), "vila isabel");
  assert.equal(normalizar("Pq das Laranjeiras"), "parque das laranjeiras");
  assert.equal(normalizar("Bras"), "bras");
});

test("bairro genérico + lugar: 'Sul (Aguas Claras)' = 'Águas Claras Sul', nunca o 'Sul' solto", () => {
  assert.equal(bairroConfere("Sul (Aguas Claras)", "Águas Claras Sul"), true);
  assert.equal(bairroConfere("Sul (Aguas Claras)", "Sul (Águas Claras)"), true);
  assert.equal(bairroConfere("Sul (Aguas Claras)", "Sul (Taguatinga)"), false);
  assert.equal(bairroConfere("Sul (Aguas Claras)", "Sul"), false);
  assert.equal(bairroParaBusca("Sul (Aguas Claras)"), "Aguas Claras Sul");
});

test("nome com distrito entre parênteses: vale o nome da frente ('Freguesia (Jacarepagua)')", () => {
  assert.equal(bairroConfere("Freguesia (Jacarepagua)", "Freguesia (Jacarepaguá)"), true);
  assert.equal(bairroConfere("Freguesia (Jacarepagua)", "Freguesia"), true);
  assert.equal(bairroConfere("Novo Horizonte (Manilha)", "Novo Horizonte"), true);
  assert.equal(bairroConfere("Novo Horizonte (Manilha)", "Novo Horizonte (Iguabinha)"), true); // mesmo nome de frente: aceitável, a mediana aguenta
  assert.equal(bairroConfere("Centro (Japuiba)", "Centro"), false);
  assert.equal(bairroParaBusca("Freguesia (Jacarepagua)"), "Freguesia");
  assert.equal(bairroParaBusca("Asa Norte"), "Asa Norte");
});

test("número de setor ou numeral romano no fim: 'Parque da Barragem Setor 11' = 'Parque da Barragem'", () => {
  assert.equal(bairroConfere("Parque da Barragem Setor 11", "Parque da Barragem"), true);
  assert.equal(bairroConfere("Morada do Sol II", "Morada do Sol"), true);
  assert.equal(bairroConfere("Asa Norte", "Samambaia Norte"), false);
  assert.ok(variantesBairro("Parque da Barragem Setor 11").includes("parque da barragem"));
});

test("bairro dentro do endereço: Santander (' - BAIRRO') e Biasi (vírgulas)", () => {
  assert.equal(bairroDoEndereco("RUA DOM AQUINO 1660 - CENTRO", "Campo Grande"), "CENTRO");
  assert.equal(bairroDoEndereco("RUA COMANDANTE ARISTIDES GARNIER 410 CONDOMINIO EDIFICIO GARNIER II APTO 402 - PENHA CIRCULAR", "Rio de Janeiro"), "PENHA CIRCULAR");
  assert.equal(bairroDoEndereco("Avenida T-4, 995, Setor Bueno, Goiânia/GO", "Goiânia"), "Setor Bueno");
  assert.equal(bairroDoEndereco("Rua B-3, Parque das Laranjeiras, Goiânia/GO", "Goiânia"), "Parque das Laranjeiras");
  assert.equal(bairroDoEndereco("Estrada do Matadouro, 37", "Salvador"), null);
  assert.equal(bairroDoEndereco("Rua Româ, 234", "Vargem Grande Paulista"), null);
  assert.equal(bairroDoEndereco("Rua das Flores, 123, Bloco 2, Cidade/SP", "Cidade"), null);
  assert.equal(bairroDoEndereco("Casa - Horto Florestal - São Paulo/SP. Rua Eugênio da Silva, 133, Horto Florestal, São Paulo/SP. Lance mínimo R$ 646.850,00. Leilão em 15/12/2026.", "São Paulo"), "Horto Florestal");
  assert.equal(bairroDoEndereco("Casa no Centro em Itumbiara/GO. Rua Doutor Valdivino Vaz, 237, Centro, Itumbiara/GO. Lance mínimo R$ 2.049.841,11. Leilão em 05/01/2027.", "Itumbiara"), "Centro");
  assert.equal(bairroDoEndereco("Casa no Residencial Cohacol 5 em Jataí/GO. Rua A-8, Residencial Cohacol 5, Jataí/GO. Lance mínimo R$ 176.130,00.", "Jataí"), "Residencial Cohacol 5");
  assert.equal(bairroDoEndereco("RUA PRIMAVERA S/N BLOCO B APTO 303 - COND. VILLA DAS FLORES - CIDADE OSFAYA", "Luziânia"), "CIDADE OSFAYA");
  assert.equal(bairroDoEndereco("Avenida das Nações Unidas, 14401, São Paulo, SP", "São Paulo"), null);
  assert.equal(bairroDoEndereco("Rua 1430-Therezia Holler Scheller, s/n", "Jaraguá do Sul"), null);
  assert.equal(bairroDoEndereco(null), null);
});
