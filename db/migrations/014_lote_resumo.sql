-- Retenção do histórico: depois de 90 dias fora do leilão, as leituras de um lote são trocadas por uma linha-resumo.
-- O lote em si (tabela `lote`) continua. Ver `python -m coletor reter-historico`.
create table if not exists lote_resumo (
    lote_id             bigint primary key references lote(id),
    status_final        text,
    primeira_leitura_em timestamptz,
    ultima_leitura_em   timestamptz,
    removido_em         timestamptz,
    n_leituras          integer not null,
    lance_inicial       numeric,
    lance_final         numeric,
    lance_menor         numeric,
    lance_maior         numeric,
    praca_final         smallint,
    resumido_em         timestamptz not null default now()
);
