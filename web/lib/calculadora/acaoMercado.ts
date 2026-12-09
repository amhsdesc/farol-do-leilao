"use server";

import { acesso } from "@/lib/acesso";
import { consulta } from "@/lib/db";
import { pesquisarValorMercado, type EntradaPesquisaMercado, type ResultadoPesquisaMercado } from "./pesquisaMercado.ts";

const POR_PESSOA_DIA = 20;
const TOTAL_DIA = 200;

/** Conta a pesquisa de hoje e diz se ainda cabe no limite. */
async function dentroDoLimite(usuarioId: number) {
  try {
    const [r] = await consulta<{ meu: number; total: number }>(
      `with meu as (
         insert into uso_pesquisa_mercado (usuario_id, dia, n) values ($1, current_date, 1)
         on conflict (usuario_id, dia) do update set n = uso_pesquisa_mercado.n + 1
         returning n
       )
       select (select n from meu) meu,
              (select coalesce(sum(n), 0) from uso_pesquisa_mercado where dia = current_date and usuario_id <> $1)::int
              + (select n from meu) total`,
      [usuarioId],
    );
    return r.meu <= POR_PESSOA_DIA && r.total <= TOTAL_DIA;
  } catch (e) {
    if ((e as { code?: string }).code === "42P01") return true; // tabela ainda não criada (migração 013 na próxima coleta)
    throw e;
  }
}

const curto = (v: unknown, max: number) => String(v ?? "").slice(0, max).trim();

export async function pesquisarMercadoAssinante(e: EntradaPesquisaMercado): Promise<ResultadoPesquisaMercado> {
  const { assinante, usuario } = await acesso();
  if (!assinante || !usuario) return { ok: false, erro: "A pesquisa de valor de mercado é para assinantes." };
  if (!(await dentroDoLimite(usuario.id))) return { ok: false, erro: "Você chegou ao limite de pesquisas de hoje. Amanhã libera de novo." };
  // os textos vão para a busca: só o necessário, em tamanho curto
  return pesquisarValorMercado({
    uf: curto(e.uf, 2),
    cidade: curto(e.cidade, 60),
    bairro: curto(e.bairro, 60) || null,
    tipo: curto(e.tipo, 20),
    area: Number(e.area) || 0,
    quartos: Number(e.quartos) || null,
  });
}
