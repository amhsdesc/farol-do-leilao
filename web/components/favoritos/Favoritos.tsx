"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, useTransition } from "react";
import { alternarFavorito } from "@/app/favoritos/acoes";

type Contexto = { assinante: boolean; ids: Set<number>; marcar: (id: number, sim: boolean) => void };

const ContextoFavoritos = createContext<Contexto>({ assinante: false, ids: new Set(), marcar: () => {} });

/** Guarda no navegador quais imóveis a pessoa favoritou, para todos os corações da tela concordarem. */
export function ProvedorFavoritos({ assinante, ids, children }: { assinante: boolean; ids: number[]; children: React.ReactNode }) {
  const [conjunto, setConjunto] = useState(() => new Set(ids));
  const chave = ids.join(",");
  useEffect(() => setConjunto(new Set(ids)), [chave]); // eslint-disable-line react-hooks/exhaustive-deps
  const marcar = (id: number, sim: boolean) =>
    setConjunto((atual) => {
      const novo = new Set(atual);
      if (sim) novo.add(id);
      else novo.delete(id);
      return novo;
    });
  return <ContextoFavoritos.Provider value={{ assinante, ids: conjunto, marcar }}>{children}</ContextoFavoritos.Provider>;
}

/** Coração do cartão e do balão (só o ícone) ou botão com texto (ficha). Quem não assina vai para os planos. */
export function BotaoFavorito({ imovelId, comTexto = false }: { imovelId: number; comTexto?: boolean }) {
  const { assinante, ids, marcar } = useContext(ContextoFavoritos);
  const [pendente, iniciar] = useTransition();
  const [erro, setErro] = useState("");
  const router = useRouter();
  const ligado = ids.has(imovelId);
  const rotulo = !assinante ? "Favoritar (para assinantes)" : ligado ? "Tirar dos favoritos" : "Favoritar";

  function clicar() {
    if (!assinante) return router.push("/assinar");
    setErro("");
    marcar(imovelId, !ligado); // responde na hora; volta atrás se o servidor recusar
    iniciar(async () => {
      const r = await alternarFavorito(imovelId, !ligado);
      if (!r.ok) {
        marcar(imovelId, ligado);
        setErro(r.erro);
      }
    });
  }

  const coracao = (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path
        d="M12 20s-7.5-4.6-9.2-9.3C1.700 7.500 3.800 4.500 7 4.500c2 0 3.700 1.100 5 3 1.300-1.900 3-3 5-3 3.200 0 5.300 3 4.200 6.200C19.500 15.400 12 20 12 20z"
        fill={ligado ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );

  if (comTexto) {
    return (
      <span className="botao-alerta-wrap">
        <button type="button" className={`botao secundario${ligado ? " favoritado" : ""}`} onClick={clicar} disabled={pendente} aria-pressed={ligado}>
          {coracao} {ligado ? "Nos favoritos" : "Favoritar"}
        </button>
        {erro && <span className="nota ruim aviso-alerta">{erro}</span>}
      </span>
    );
  }
  return (
    <button
      type="button"
      className={`coracao${ligado ? " favoritado" : ""}`}
      onClick={clicar}
      disabled={pendente}
      aria-pressed={ligado}
      aria-label={rotulo}
      title={erro || rotulo}
    >
      {coracao}
    </button>
  );
}
