"use server";

import { acesso } from "@/lib/acesso";
import { consulta } from "@/lib/db";
import { resumo } from "@/lib/consultas";
import { bairroDoEndereco } from "./bairros.ts";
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

/** Depois de tantas tentativas sem resultado, a reserva com IA (que custa tokens) não é mais usada para o imóvel. */
const FALHAS_ATE_PARAR_IA = 2;

type Guardada = { resultado: ResultadoPesquisaMercado | null; falhas: number; criada_em: string | null };

/** O que já foi pesquisado para este imóvel. Tabela ainda não criada (migração 016) = nada guardado. */
async function lerGuardada(imovelId: number): Promise<Guardada> {
  try {
    const [r] = await consulta<Guardada>(
      "select resultado, falhas, criada_em from pesquisa_mercado_imovel where imovel_id = $1",
      [imovelId],
    );
    return r ?? { resultado: null, falhas: 0, criada_em: null };
  } catch (e) {
    if ((e as { code?: string }).code === "42P01") return { resultado: null, falhas: 0, criada_em: null };
    throw e;
  }
}

async function guardar(imovelId: number, r: ResultadoPesquisaMercado) {
  try {
    if (r.ok) {
      await consulta(
        `insert into pesquisa_mercado_imovel (imovel_id, resultado) values ($1, $2)
         on conflict (imovel_id) do update set resultado = excluded.resultado, criada_em = now()
         where pesquisa_mercado_imovel.resultado is null`,
        [imovelId, JSON.stringify(r)],
      );
    } else {
      await consulta(
        `insert into pesquisa_mercado_imovel (imovel_id, falhas) values ($1, 1)
         on conflict (imovel_id) do update set falhas = pesquisa_mercado_imovel.falhas + 1`,
        [imovelId],
      );
    }
  } catch (e) {
    if ((e as { code?: string }).code !== "42P01") throw e; // sem a tabela, segue sem guardar
  }
}

export async function pesquisarMercadoAssinante(e: EntradaPesquisaMercado & { imovelId?: number }): Promise<ResultadoPesquisaMercado> {
  const { assinante, usuario } = await acesso();
  if (!assinante || !usuario) return { ok: false, erro: "A pesquisa de valor de mercado é para assinantes." };

  // os textos vão para a busca: só o necessário, em tamanho curto
  let entrada: EntradaPesquisaMercado = {
    uf: curto(e.uf, 2),
    cidade: curto(e.cidade, 60),
    bairro: curto(e.bairro, 60) || null,
    tipo: curto(e.tipo, 20),
    area: Number(e.area) || 0,
    quartos: Number(e.quartos) || null,
  };

  // Trava: um imóvel é pesquisado uma vez só. Resultado guardado volta na hora, sem custo e sem gastar o limite do dia.
  const imovelId = Number.isInteger(e.imovelId) && Number(e.imovelId) > 0 ? Number(e.imovelId) : null;
  let falhas = 0;
  if (imovelId) {
    const g = await lerGuardada(imovelId);
    if (g.resultado?.ok) return { ...g.resultado, guardadaEm: g.criada_em ? new Date(g.criada_em).toISOString() : undefined };
    falhas = g.falhas;
    // A chave é o imóvel: a pesquisa usa os dados DELE (do banco), não o que veio do navegador.
    const im = await resumo(imovelId);
    if (!im) return { ok: false, erro: "Imóvel não encontrado." };
    entrada = {
      uf: im.uf ?? entrada.uf,
      cidade: im.cidade ?? entrada.cidade,
      bairro: im.bairro?.trim() || bairroDoEndereco(im.endereco, im.cidade) || null,
      tipo: im.tipo,
      area: im.area ?? entrada.area,
      quartos: im.quartos ?? entrada.quartos,
    };
  }

  if (!(await dentroDoLimite(usuario.id))) return { ok: false, erro: "Você chegou ao limite de pesquisas de hoje. Amanhã libera de novo." };
  const r = await pesquisarValorMercado(entrada, { semIA: falhas >= FALHAS_ATE_PARAR_IA });
  if (imovelId) await guardar(imovelId, r);
  return r;
}
