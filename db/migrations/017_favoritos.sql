-- "Meus favoritos": imóveis que o assinante guardou para acompanhar. Diferente de `alerta`: não tem limite
-- por plano e não manda aviso (o aviso continua sendo o alerta, que a pessoa liga se quiser).
create table if not exists favorito (
    usuario_id    integer not null references users(id) on delete cascade,
    imovel_id     bigint not null references imovel(id) on delete cascade,
    lance_inicial numeric,          -- lance mínimo no dia em que foi guardado, para mostrar se o preço mudou
    criado_em     timestamptz not null default now(),
    primary key (usuario_id, imovel_id)
);
