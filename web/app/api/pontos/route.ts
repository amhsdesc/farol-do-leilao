import { NextResponse } from "next/server";
import { acesso } from "@/lib/acesso";
import { aplicarAcesso, lerFiltros } from "@/lib/busca/filtros";
import { pontos, semLocalizacao } from "@/lib/consultas";

export const dynamic = "force-dynamic";

// GET /api/pontos[?filtros de assinante] → { pontos: [[id, lat, lon, desconto], ...], sem_local: n }
export async function GET(req: Request) {
  const { assinante } = await acesso();
  const { filtros, bloqueados } = aplicarAcesso(lerFiltros(new URL(req.url).searchParams), assinante);
  const [ps, sem_local] = await Promise.all([pontos(filtros), semLocalizacao(filtros)]);
  // Sem nenhum parâmetro a resposta é igual para todo mundo: pode ficar no cache da Vercel. Com filtro, nunca
  // (o cache é por endereço, e um visitante receberia o resultado filtrado de um assinante).
  const publica = !new URL(req.url).search;
  return NextResponse.json(
    { pontos: ps, sem_local, bloqueados },
    { headers: { "Cache-Control": publica ? "public, max-age=300, s-maxage=3600, stale-while-revalidate=86400" : "private, no-store" } },
  );
}
