import type { MetadataRoute } from "next";
import { consulta } from "@/lib/db";

export const dynamic = "force-dynamic"; // o banco não está disponível na hora do build

const SITE = "https://www.faroldoleilao.com.br";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const imoveis = await consulta<{ id: number }>("select imovel_id id from vw_busca order by imovel_id desc limit 49000");
  return ["", "/assinar", "/contato", "/termos", "/privacidade", ...imoveis.map((i) => `/imovel/${i.id}`)].map((c) => ({ url: SITE + c }));
}
