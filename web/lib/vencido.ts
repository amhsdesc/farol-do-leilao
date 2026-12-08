/** Mesma regra da função data_ainda_vale do banco (migração 011), para a ficha do imóvel. */
export function venceu(l: { modalidade: string; data_praca1: string | Date | null; data_praca2: string | Date | null }, agora = Date.now()): boolean {
  if (l.modalidade === "venda_direta") return false;
  const datas = [l.data_praca1, l.data_praca2].filter(Boolean).map((d) => +new Date(d!));
  if (!datas.length) return false;
  const ultima = Math.max(...datas);
  const soDia = new Date(ultima).toLocaleTimeString("pt-BR", { timeZone: "America/Sao_Paulo", hour: "2-digit", minute: "2-digit" }) === "00:00";
  return ultima + (soDia ? 86_400_000 : 0) < agora;
}
