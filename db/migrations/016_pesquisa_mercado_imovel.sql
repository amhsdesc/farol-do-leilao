-- Pesquisa de valor de mercado: uma por imóvel. O resultado bom fica guardado e nunca é pesquisado de novo.
-- `falhas` conta tentativas sem resultado: depois de 2, a reserva com IA (que custa tokens) não é mais usada para esse imóvel.
create table if not exists pesquisa_mercado_imovel (
    imovel_id  bigint primary key,
    resultado  jsonb,
    falhas     integer not null default 0,
    criada_em  timestamptz not null default now()
);
