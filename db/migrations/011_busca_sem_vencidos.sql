-- Busca sem leilões vencidos nem lances irrisórios; e "Rio De Janeiro" vira "Rio de Janeiro".
-- Uma data ainda vale até a hora do leilão; quando a fonte só informa o dia (00:00), vale até o fim do dia.
create or replace function data_ainda_vale(d timestamptz) returns boolean language sql stable as $$
    select d + case when (d at time zone 'America/Sao_Paulo')::time = '00:00' then interval '1 day' else interval '0' end >= now()
$$;

drop view if exists vw_busca;
create view vw_busca as
with ativos as (
    select l.*,
           row_number() over (partition by l.imovel_id
                              order by l.lance_minimo nulls last, l.ultimo_visto_em desc) as ordem,
           count(*) over (partition by l.imovel_id) as n_fontes,
           case when bool_or(l.ocupacao = 'ocupado') over (partition by l.imovel_id) then 'ocupado'
                when bool_or(l.ocupacao = 'desocupado') over (partition by l.imovel_id) then 'desocupado'
                else 'nao_informado' end as ocupacao_consolidada,
           -- dívidas: se alguma fonte diz que ficam com o arrematante, vale essa (a mais cautelosa)
           case when bool_or(l.debitos_por_conta = 'arrematante') over (partition by l.imovel_id) then 'arrematante'
                when bool_or(l.debitos_por_conta = 'vendedor') over (partition by l.imovel_id) then 'vendedor'
                else 'nao_informado' end as debitos_consolidado,
           max(l.comitente) over (partition by l.imovel_id) as comitente_consolidado,
           min(l.primeiro_visto_em) over (partition by l.imovel_id) as primeiro_visto_imovel
    from lote l
    where l.status in ('ativo', 'suspenso') and l.imovel_id is not null
      -- leilão cuja última data já passou sai da busca (o lote e o histórico continuam no banco)
      and (l.modalidade = 'venda_direta'
           or coalesce(data_ainda_vale(greatest(l.data_praca1, l.data_praca2)), true))
)
select i.id                          as imovel_id,
       i.tipo, i.uf, i.cidade, i.bairro, i.endereco,
       coalesce(i.area_privativa, i.area_total, i.area_terreno) as area,
       i.quartos, i.vagas,
       i.geom,
       st_y(i.geom::geometry)        as lat,
       st_x(i.geom::geometry)        as lon,
       i.geo_precisao,
       i.tags,
       a.id                          as lote_id,
       a.fonte_id,
       f.nome                        as fonte_nome,
       a.comitente_consolidado       as comitente,
       a.leiloeiro,
       a.url, a.titulo, a.modalidade, a.status,
       a.valor_avaliacao,
       -- lance abaixo de R$ 1.000 é marcador da fonte ou erro de leitura: aparece como "não informado"
       case when a.lance_minimo >= 1000 then a.lance_minimo end as lance_minimo,
       a.praca_atual,
       a.data_praca1, a.data_praca2,
       -- a próxima data de lance que ainda vai acontecer (venda direta não tem)
       case when a.praca_atual is distinct from 2 and data_ainda_vale(a.data_praca1) then a.data_praca1
            when data_ainda_vale(a.data_praca2) then a.data_praca2
            when data_ainda_vale(a.data_praca1) then a.data_praca1 end as data_leilao,
       a.ocupacao_consolidada        as ocupacao,
       a.debitos_consolidado         as debitos_por_conta,
       a.aceita_financiamento, a.aceita_fgts, a.aceita_parcelamento,
       a.fotos[1]                    as foto,
       cardinality(a.fotos)          as n_fotos,
       a.n_fontes,
       case when a.valor_avaliacao > 0 and a.lance_minimo >= 1000
            then round(1 - a.lance_minimo / a.valor_avaliacao, 4) end as desconto_avaliacao,
       case when a.lance_minimo >= 1000 and coalesce(i.area_privativa, i.area_total, i.area_terreno) > 0
            then round(a.lance_minimo / coalesce(i.area_privativa, i.area_total, i.area_terreno), 2) end as preco_m2,
       -- lance caiu nos últimos 30 dias (2ª praça, nova rodada da Caixa, desconto novo...)
       coalesce((select max(le.lance_minimo) from leitura le
                 where le.lote_id = a.id and le.lida_em > now() - interval '30 days'), 0) > a.lance_minimo
                                     as preco_caiu,
       a.primeiro_visto_imovel       as primeiro_visto_em,
       a.ultimo_visto_em
from ativos a
join imovel i on i.id = a.imovel_id
join fonte  f on f.id = a.fonte_id
where a.ordem = 1;

update imovel set cidade = replace(cidade, ' De ', ' de ') where cidade like '% De %';
update imovel set cidade = replace(cidade, ' Da ', ' da ') where cidade like '% Da %';
update imovel set cidade = replace(cidade, ' Do ', ' do ') where cidade like '% Do %';
update imovel set cidade = replace(cidade, ' Das ', ' das ') where cidade like '% Das %';
update imovel set cidade = replace(cidade, ' Dos ', ' dos ') where cidade like '% Dos %';
update imovel set cidade = replace(cidade, ' E ', ' e ') where cidade like '% E %';
update imovel set bairro = replace(bairro, ' De ', ' de ') where bairro like '% De %';
update imovel set bairro = replace(bairro, ' Da ', ' da ') where bairro like '% Da %';
update imovel set bairro = replace(bairro, ' Do ', ' do ') where bairro like '% Do %';
update imovel set bairro = replace(bairro, ' Das ', ' das ') where bairro like '% Das %';
update imovel set bairro = replace(bairro, ' Dos ', ' dos ') where bairro like '% Dos %';
update imovel set bairro = replace(bairro, ' E ', ' e ') where bairro like '% E %';
