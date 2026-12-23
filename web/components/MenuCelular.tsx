"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

/** Menu recolhido (celular e telas médias, abaixo de 1100 px). Fecha sozinho ao trocar de página. */
export function MenuCelular({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);
  const caminho = usePathname();
  useEffect(() => {
    ref.current?.removeAttribute("open");
  }, [caminho]);
  return (
    <details className="menu-celular" ref={ref}>
      <summary aria-label="Abrir menu">☰</summary>
      <nav aria-label="Principal no celular" onClick={() => ref.current?.removeAttribute("open")}>
        {children}
      </nav>
    </details>
  );
}
