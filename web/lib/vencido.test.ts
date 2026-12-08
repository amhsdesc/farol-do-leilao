import assert from "node:assert/strict";
import { test } from "node:test";
import { venceu } from "./vencido.ts";

const agora = +new Date("2026-12-08T18:00:00-03:00");
const l = (d1: string | null, d2: string | null = null, modalidade = "judicial") => ({ modalidade, data_praca1: d1, data_praca2: d2 });

test("leilão vencido pela hora, ou pelo fim do dia quando não há hora", () => {
  assert.equal(venceu(l("2026-12-08T10:00:00-03:00"), agora), true);
  assert.equal(venceu(l("2026-12-08T00:00:00-03:00"), agora), false);
  assert.equal(venceu(l("2026-12-07T00:00:00-03:00"), agora), true);
  assert.equal(venceu(l("2026-12-01T10:00:00-03:00", "2026-12-20T10:00:00-03:00"), agora), false);
  assert.equal(venceu(l("2017-05-22T10:00:00-03:00", null, "venda_direta"), agora), false);
  assert.equal(venceu(l(null), agora), false);
});
