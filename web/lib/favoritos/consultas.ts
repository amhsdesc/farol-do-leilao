import { consulta } from "@/lib/db";

export type Favorito = {
  imovel_id: number;
  criado_em: string;
  lance_inicial: number | null;
  encerrado: boolean;
  tipo: string;
  uf: string | null;
  cidade: string | null;
  bairro: string | null;
  quartos: number | null;
  area: number | null;
  comitente: string | null;
  foto: string | null;
  lance_minimo: number | null;
  modalidade: string | null;
  praca_atual: number | null;
  data_leilao: string | null;
  alerta_ativo: boolean;
};

/** Ids guardados pela pessoa, para pintar os corações. Se a migração 017 ainda não rodou, o site segue sem eles. */
export async function idsFavoritos(usuarioId: number): Promise<number[]> {
  try {
    const linhas = await consulta<{ imovel_id: number }>("select imovel_id from favorito where usuario_id = $1", [usuarioId]);
    return linhas.map((l) => l.imovel_id);
  } catch (e) {
    console.error("idsFavoritos", e);
    return [];
  }
}

/** Favoritos com a situação de hoje. Os que saíram do leilão continuam na lista (com o último valor publicado), no fim. */
export async function meusFavoritos(usuarioId: number): Promise<Favorito[]> {
  return consulta<Favorito>(
    `select f.imovel_id, f.criado_em, f.lance_inicial::float8 lance_inicial, v.imovel_id is null encerrado,
            i.tipo, i.uf, i.cidade, i.bairro, i.quartos,
            coalesce(i.area_privativa, i.area_total, i.area_terreno)::float8 area,
            coalesce(v.comitente, u.comitente) comitente,
            coalesce(v.foto, u.foto) foto,
            case when v.imovel_id is null then u.lance_minimo else v.lance_minimo end::float8 lance_minimo,
            v.modalidade, v.praca_atual, v.data_leilao,
            coalesce(a.ativo, false) alerta_ativo
     from favorito f
     join imovel i on i.id = f.imovel_id
     left join vw_busca v on v.imovel_id = f.imovel_id
     left join lateral (
       select l.comitente, l.fotos[1] foto, case when l.lance_minimo >= 1000 then l.lance_minimo end lance_minimo
       from lote l where v.imovel_id is null and l.imovel_id = f.imovel_id
       order by l.ultimo_visto_em desc limit 1
     ) u on true
     left join alerta a on a.usuario_id = f.usuario_id and a.tipo = 'imovel' and a.imovel_id = f.imovel_id
     where f.usuario_id = $1
     order by (v.imovel_id is null), v.data_leilao nulls last, f.criado_em desc`,
    [usuarioId],
  );
}
