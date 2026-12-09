-- Limite diário da pesquisa de valor de mercado (cada pesquisa sem cache pode custar uma chamada de IA).
create table if not exists uso_pesquisa_mercado (
    usuario_id bigint not null,
    dia date not null,
    n integer not null default 0,
    primary key (usuario_id, dia)
);
