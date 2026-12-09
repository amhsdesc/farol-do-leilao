import Link from "next/link";

export default function NaoEncontrada() {
  return (
    <main className="pagina">
      <h1>Página não encontrada</h1>
      <p>O endereço pode ter mudado ou o imóvel saiu do ar.</p>
      <p><Link href="/" className="botao">Ver imóveis à venda</Link></p>
    </main>
  );
}
