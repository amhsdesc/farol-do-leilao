import type { Metadata } from "next";

export const metadata: Metadata = { title: "Contato" };

const EMAIL = "contato.faroldoleilao@gmail.com";

export default function Contato() {
  return (
    <main className="pagina">
      <section className="painel">
        <h1>Fale com a gente</h1>
        <p>Dúvida, erro num imóvel ou pedido sobre seus dados: escreva para <a href={`mailto:${EMAIL}`}>{EMAIL}</a>.</p>
        <p className="muted">Se for sobre um imóvel, mande o endereço da ficha.</p>
      </section>
    </main>
  );
}
