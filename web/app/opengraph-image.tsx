import { ImageResponse } from "next/og";

export const alt = "Farol do Leilão: Encontre. Faça a conta. Decida.";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Imagem() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", padding: 90, background: "#1e1b2e", color: "#fff" }}>
        <div style={{ fontSize: 40, color: "#ffc93c" }}>farol do leilão</div>
        <div style={{ fontSize: 80, marginTop: 24 }}>Encontre. Faça a conta. Decida.</div>
        <div style={{ fontSize: 34, marginTop: 24, color: "#cfccdd" }}>Imóveis de leilão da Caixa, bancos e leiloeiros oficiais num mapa só.</div>
      </div>
    ),
    size,
  );
}
