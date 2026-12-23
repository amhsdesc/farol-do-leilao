/** Regras puras dos favoritos (sem banco), para rodar no `node --test`. */

/** O que mudou no lance mínimo desde o dia em que a pessoa guardou o imóvel (null = nada a mostrar). */
export function mudancaPreco(inicial: number | null, atual: number | null): { caiu: boolean; antes: number } | null {
  if (inicial == null || atual == null || inicial === atual) return null;
  return { caiu: atual < inicial, antes: inicial };
}
