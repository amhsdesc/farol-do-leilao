"use client";

export default function Erro({ reset }: { reset: () => void }) {
  return (
    <main className="pagina">
      <h1>Algo deu errado do nosso lado</h1>
      <p>Tente de novo em instantes.</p>
      <p><button type="button" className="botao" onClick={() => reset()}>Tentar de novo</button></p>
    </main>
  );
}
