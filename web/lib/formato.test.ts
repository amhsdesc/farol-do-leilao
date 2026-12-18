import assert from "node:assert/strict";
import { test } from "node:test";
import { maisDe } from "./formato.ts";

test("maisDe arredonda para baixo de 5 em 5 mil", () => {
  assert.equal(maisDe(74738), "+70.000");
  assert.equal(maisDe(75000), "+75.000");
  assert.equal(maisDe(79999), "+75.000");
  assert.equal(maisDe(80001), "+80.000");
  assert.equal(maisDe(104999), "+100.000");
});

test("maisDe abaixo de 5 mil mostra o número exato", () => {
  assert.equal(maisDe(4999), "4.999");
  assert.equal(maisDe(0), "0");
});
