import type { Metadata } from "next";
import Link from "next/link";
import BotaoAlerta from "@/components/alertas/BotaoAlerta";
import { quandoLeilao, tituloCurto } from "@/components/busca/CardImovel";
import { BotaoFavorito } from "@/components/favoritos/Favoritos";
import Travado from "@/components/Travado";
import { acesso } from "@/lib/acesso";
import { meusFavoritos } from "@/lib/favoritos/consultas";
import { mudancaPreco } from "@/lib/favoritos/regras";
import { area, reais } from "@/lib/formato";

export const metadata: Metadata = { title: "Meus favoritos" };
export const dynamic = "force-dynamic";

export default async function Favoritos() {
  const { assinante, usuario } = await acesso();
  if (!assinante || !usuario) {
    return (
      <Travado
        titulo="Guarde os imóveis que interessam"
        texto="Toque no coração e acompanhe tudo numa lista só, sem limite."
        itens={[
          "Lance atual e data da próxima praça",
          "Aviso na lista se o preço mudou desde que você guardou",
          "O que já saiu do leilão fica marcado como encerrado",
        ]}
      />
    );
  }

  const favoritos = await meusFavoritos(usuario.id).catch((e) => {
    console.error("meusFavoritos", e);
    return null;
  });

  return (
    <main className="pagina estreita alertas-pagina">
      <header className="calc-topo">
        <h1 className="titulo-pagina">Meus favoritos</h1>
        <p className="texto">Os imóveis que você guardou. Quer ser avisado antes do leilão? Ligue o aviso no imóvel.</p>
      </header>

      {favoritos === null && <div className="painel vazio-calc"><p>Não deu para abrir sua lista agora. Tente de novo em instantes.</p></div>}

      {favoritos?.length === 0 && (
        <div className="painel vazio-calc">
          <h2>Nenhum favorito ainda</h2>
          <p>Toque no coração de um imóvel no <Link href="/">mapa</Link> para guardar aqui.</p>
        </div>
      )}

      {!!favoritos?.length && (
        <section className="painel lista-alertas">
          <h2>{favoritos.length} imóve{favoritos.length === 1 ? "l" : "is"}</h2>
          <ul>
            {favoritos.map((f) => {
              const mudou = f.encerrado ? null : mudancaPreco(f.lance_inicial, f.lance_minimo);
              const quando = f.encerrado
                ? null
                : quandoLeilao({ modalidade: f.modalidade ?? "outros", praca_atual: f.praca_atual, data_leilao: f.data_leilao });
              return (
                <li key={f.imovel_id} className={`linha-alerta${f.encerrado ? " pausado" : ""}`}>
                  <div className="linha-alerta-foto" style={f.foto ? { backgroundImage: `url(${f.foto})` } : undefined} />
                  <div className="linha-alerta-info">
                    <Link href={`/imovel/${f.imovel_id}`}>{tituloCurto(f)}</Link>
                    <span className="muted">
                      {[f.cidade && `${f.cidade}/${f.uf}`, area(f.area), f.comitente].filter(Boolean).join(" · ")}
                    </span>
                    <span className="num">
                      {f.encerrado ? "Último lance mínimo" : "Lance mínimo"} <b>{reais(f.lance_minimo)}</b>
                    </span>
                    {mudou && (
                      <span className={`num ${mudou.caiu ? "bom" : "ruim"}`}>
                        {mudou.caiu ? "Baixou" : "Subiu"}: era {reais(mudou.antes)} quando você guardou
                      </span>
                    )}
                    {quando && <span className="cartao-quando">{quando}</span>}
                    {f.encerrado && <span className="chip chip-aviso favorito-encerrado">Encerrado</span>}
                  </div>
                  <div className="favorito-acoes">
                    {!f.encerrado && (
                      <BotaoAlerta imovelId={f.imovel_id} ativoInicial={f.alerta_ativo} textoCriar="Me avise" />
                    )}
                    <BotaoFavorito imovelId={f.imovel_id} />
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </main>
  );
}
