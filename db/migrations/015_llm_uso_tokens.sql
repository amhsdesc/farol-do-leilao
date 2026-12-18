-- Tokens gastos na IA, por dia, de onde veio (coletor ou site) e modelo. A API devolve `usage` em cada resposta;
-- guardamos a soma para calcular o custo real (python -m coletor custo-llm) em vez de estimar.
create table if not exists llm_uso_tokens (
    dia             date   not null,
    origem          text   not null,   -- coletor | site
    modelo          text   not null,
    chamadas        integer not null default 0,
    tokens_entrada  bigint  not null default 0,
    tokens_saida    bigint  not null default 0,
    primary key (dia, origem, modelo)
);
