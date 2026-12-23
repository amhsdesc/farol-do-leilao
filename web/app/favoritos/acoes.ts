"use server";

import { revalidatePath } from "next/cache";
import { acesso } from "@/lib/acesso";
import { consulta } from "@/lib/db";

export type ResultadoFavorito = { ok: true; favorito: boolean } | { ok: false; erro: string };

/** Guarda ou tira um imóvel dos favoritos. A trava de assinante vale aqui, no servidor. */
export async function alternarFavorito(imovelId: number, guardar: boolean): Promise<ResultadoFavorito> {
  const { usuario, assinante } = await acesso();
  if (!usuario) return { ok: false, erro: "Entre na sua conta para guardar favoritos." };
  if (!assinante) return { ok: false, erro: "Favoritos são para assinantes." };
  if (!Number.isInteger(imovelId) || imovelId <= 0) return { ok: false, erro: "Imóvel inválido." };

  try {
    if (guardar) {
      // o lance de hoje sai do banco, nunca do navegador
      await consulta(
        `insert into favorito (usuario_id, imovel_id, lance_inicial)
         select $1, i.id, v.lance_minimo from imovel i left join vw_busca v on v.imovel_id = i.id where i.id = $2
         on conflict (usuario_id, imovel_id) do nothing`,
        [usuario.id, imovelId],
      );
    } else {
      await consulta("delete from favorito where usuario_id = $1 and imovel_id = $2", [usuario.id, imovelId]);
    }
  } catch (e) {
    console.error("alternarFavorito", e);
    return { ok: false, erro: "Não deu para salvar agora. Tente de novo em instantes." };
  }
  revalidatePath("/favoritos");
  return { ok: true, favorito: guardar };
}
