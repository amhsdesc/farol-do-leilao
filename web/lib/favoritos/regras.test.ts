import assert from "node:assert/strict";
import { test } from "node:test";
import { mudancaPreco } from "./regras.ts";

test("preço que caiu ou subiu desde que foi guardado", () => {
  assert.deepEqual(mudancaPreco(200000, 150000), { caiu: true, antes: 200000 });
  assert.deepEqual(mudancaPreco(150000, 200000), { caiu: false, antes: 150000 });
});

test("sem mudança ou sem valor não mostra nada", () => {
  assert.equal(mudancaPreco(100000, 100000), null);
  assert.equal(mudancaPreco(null, 100000), null);
  assert.equal(mudancaPreco(100000, null), null);
});
