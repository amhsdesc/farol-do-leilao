"""Linha de comando: python -m coletor <comando>."""
from __future__ import annotations

import argparse
import csv
import logging
import sys
import os
import time
from urllib.parse import urlparse

from . import registro
from .banco import conectar, migrar
from .coleta import conexao_perdida, executar
from .config import config
from .normalizar import sem_acento, simplificar



def _tabela(linhas: list[list], cabecalho: list[str]) -> None:
    larg = [max(len(str(x)) for x in col) for col in zip(cabecalho, *linhas)] if linhas else [len(c) for c in cabecalho]
    fmt = "  ".join(f"{{:<{w}}}" for w in larg)
    print(fmt.format(*cabecalho))
    print("  ".join("-" * w for w in larg))
    for l in linhas:
        print(fmt.format(*[str(x) for x in l]))


def cmd_migrar(_):
    with conectar() as conn:
        feitas = migrar(conn)
    print("Migrações aplicadas:", ", ".join(feitas) if feitas else "nenhuma (banco já atualizado)")


def cmd_fontes(_):
    fontes = registro.carregar()
    status = {}
    try:
        with conectar() as conn, conn.cursor() as cur:
            cur.execute("""
                select f.id,
                       (select count(*) from lote l where l.fonte_id = f.id and l.status in ('ativo','suspenso')) ativos,
                       (select e.status || ' em ' || to_char(e.iniciada_em, 'DD/MM HH24:MI')
                          from execucao_coleta e where e.fonte_id = f.id order by e.id desc limit 1) ultima
                from fonte f""")
            status = {r["id"]: r for r in cur.fetchall()}
    except Exception as e:
        print(f"(banco indisponível: {e})\n")
    linhas = [[f["id"], f["tipo"], ",".join(f.get("uf", [])), "sim" if f.get("ativa") else "não",
               status.get(f["id"], {}).get("ativos", "-"), status.get(f["id"], {}).get("ultima") or "-"]
              for f in fontes.values()]
    _tabela(linhas, ["fonte", "tipo", "uf", "ativa", "lotes ativos", "última coleta"])


def atualizar_busca(conn) -> None:
    """Refaz a tabela pronta que o site usa na busca. Não bloqueia quem está lendo."""
    with conn.cursor() as cur:
        cur.execute("refresh materialized view concurrently busca_pronta")
    conn.commit()


def cmd_atualizar_busca(_):
    with conectar() as conn:
        migrar(conn)
        atualizar_busca(conn)
    print("Busca atualizada.")


HORAS_RESERVA = 12  # o GitHub roda a cada 8 h


def sem_coleta_recente(conn, fontes: list[dict], horas: int = HORAS_RESERVA) -> list[dict]:
    """Fontes sem execução `ok` com pelo menos um lote nas últimas horas (bloqueio, site fora, leitura vazia)."""
    with conn.cursor() as cur:
        cur.execute("""select distinct fonte_id from execucao_coleta
                       where status = 'ok' and lotes_lidos > 0 and iniciada_em > now() - make_interval(hours => %s)
                         and fonte_id = any(%s)""", (horas, [f["id"] for f in fontes]))
        boas = {r["fonte_id"] if isinstance(r, dict) else r[0] for r in cur.fetchall()}
    return [f for f in fontes if f["id"] not in boas]


def cmd_coletar(a):
    fontes = registro.carregar()
    if a.locais:
        # fontes que bloqueiam os servidores do GitHub: ficam com `coleta: local` no YAML e rodam na máquina local
        alvo = [f for f in fontes.values() if f.get("ativa") and f.get("coleta") == "local"]
        # `coleta: reserva`: o GitHub coleta; aqui só entra a que não teve coleta boa por lá nas últimas horas
        reservas = [f for f in fontes.values() if f.get("ativa") and f.get("coleta") == "reserva"]
        if reservas:
            with conectar() as conn:
                migrar(conn)
                alvo += sem_coleta_recente(conn, reservas)
    elif a.todas:
        # `coleta: manual` (planilha baixada à mão) só roda quando alguém informa o arquivo, por id
        alvo = [f for f in fontes.values() if f.get("ativa") and f.get("coleta") != "manual"]
    elif a.tipo:
        alvo = [f for f in fontes.values() if f.get("ativa") and f["tipo"] == a.tipo and f.get("coleta") != "manual"]
    else:
        faltando = [i for i in a.ids if i not in fontes]
        if faltando or not a.ids:
            sys.exit(f"Fonte(s) desconhecida(s): {', '.join(faltando) or '(nenhuma informada)'}. Veja: python -m coletor fontes")
        alvo = [fontes[i] for i in a.ids]
    if a.arquivo:
        if len(alvo) != 1:
            sys.exit("--arquivo vale para uma fonte só: python -m coletor coletar ID --arquivo CAMINHO")
        alvo[0] = {**alvo[0], "arquivo": a.arquivo}
    prazo = time.monotonic() + a.limite_minutos * 60 if a.limite_minutos else None
    with conectar() as conn:
        migrar(conn)
        for i, f in enumerate(alvo):
            if prazo and time.monotonic() > prazo:
                # não começa fonte nova depois do prazo: o job termina limpo antes do timeout do GitHub
                print(f"⏱ Prazo de {a.limite_minutos} min do job esgotado; ficam para a próxima rodada: "
                      f"{', '.join(x['id'] for x in alvo[i:])}", flush=True)
                break
            if conexao_perdida(conn):
                conn = conectar()
            print(f"→ {f['id']} ({f['tipo']})...", flush=True)
            r = executar(f, conn)
            if conexao_perdida(conn):
                conn = conectar()
            if r.status == "erro" and (r.mensagem or "").startswith("Conexão com o banco perdida"):
                print("  conexão com o banco caiu; reconectando e tentando de novo...", flush=True)
                r = executar(f, conn)
            c = r.contadores
            print(f"  {r.status}: {c.lidos} lidos, {c.novos} novos, {c.alterados} alterados, "
                  f"{c.removidos} removidos, {c.erros} avisos em {r.segundos:.0f}s")
            if r.mensagem:
                print(f"  {r.mensagem[:500]}")
        # No GitHub são centenas de coletas por rodada: lá a atualização é um passo só, no fim.
        if not os.getenv("SEM_ATUALIZAR_BUSCA"):
            if conexao_perdida(conn):
                conn = conectar()
            atualizar_busca(conn)


def cmd_inspecionar(a):
    from .inspecionar import inspecionar
    rel = inspecionar(a.url, usar_navegador=not a.sem_navegador)
    print(f"Plataforma: {', '.join(rel.plataformas) or 'não identificada'}")
    print(f"Links com cara de lote: {len(rel.links_lote)}")
    for l in rel.links_lote[:10]:
        print("  ", l)
    if rel.respostas_json:
        print("Respostas JSON (melhores candidatas a json_api primeiro):")
        for r in rel.respostas_json[:8]:
            print(f"   [{r['pontos']:>3} pts] {r['metodo']} {r['url'][:120]}  → {r['arquivo']}")
    print(f"Amostras salvas em: {rel.pasta}")


def _amostrar_uma(a, nome):
    """Baixa poucas páginas de lote de uma fonte e mostra o que a página tem e o banco não (não grava no banco)."""
    from .amostrar import analisar_html, comparar, salvar
    from .http import BloqueadoPorRobots, Cliente
    from .registro import carregar
    import httpx
    fonte = carregar().get(nome)
    if not fonte:
        raise SystemExit(f"Fonte desconhecida: {nome}")
    with conectar() as conn, conn.cursor() as cur:
        cur.execute(
            """select l.id, l.url, l.titulo, l.valor_avaliacao, l.lance_minimo, l.data_praca1, l.fotos, l.edital_url, l.ocupacao,
                      l.aceita_financiamento, l.processo, i.matricula, coalesce(i.area_privativa, i.area_total, i.area_terreno) area
               from lote l left join imovel i on i.id = l.imovel_id
               where l.fonte_id = %s and l.status = 'ativo' and l.url is not null
               order by (l.valor_avaliacao is null)::int + (coalesce(array_length(l.fotos,1),0) = 0)::int
                        + (l.data_praca1 is null)::int + (l.edital_url is null)::int desc, random()
               limit 200""", (nome,))
        candidatos = cur.fetchall()
    vistos, lotes = set(), []
    for c in candidatos:  # uma página por endereço (algumas fontes apontam todos os lotes para a mesma busca)
        if c["url"] not in vistos:
            vistos.add(c["url"])
            lotes.append(c)
        if len(lotes) >= a.n:
            break
    if not lotes:
        print("Nenhum lote ativo com endereço próprio nesta fonte (se a fonte é por planilha, o link aponta para a busca do site).")
        return
    cliente = Cliente(intervalo=max(2.0, float(fonte.get("intervalo_segundos") or 2)), cabecalhos=fonte.get("cabecalhos"),
                      verificar_tls=fonte.get("verificar_tls", True))
    pasta = config.pasta_dados / "amostras" / nome
    resumo = []
    for l in lotes:
        print(f"\n=== lote {l['id']}: {(l['titulo'] or '')[:70]}")
        print(f"    {l['url']}")
        try:
            r = cliente.get(l["url"], tentativas=1)
        except BloqueadoPorRobots:
            print("    robots.txt do site não permite abrir esta página: parei aqui.")
            continue
        except httpx.HTTPStatusError as e:
            print(f"    o site recusou ({e.response.status_code}): não há o que fazer daqui, não tentamos contornar.")
            continue
        except httpx.HTTPError as e:
            print(f"    falha de rede: {type(e).__name__}")
            continue
        salvar(pasta, f"{l['id']}.html", r.text)
        an = analisar_html(r.text)
        print(f"    página: {an['tamanho_texto']} caracteres de texto, {an['fotos']} foto(s), {an['valores_em_reais']} valor(es) em R$")
        if an["tamanho_texto"] < 400:
            print("    (quase sem texto: a página provavelmente é montada por JavaScript; veja `chaves_json` abaixo)")
        lote = dict(l)
        lote["fotos"] = l["fotos"] or []
        achados = comparar(lote, an)
        for campo, vista in achados:
            print(f"    FALTA NO BANCO e a página mostra → {campo}: {vista}")
        if not achados:
            print("    nada a mais na página do que já temos")
        if an["chaves_json"]:
            print(f"    chaves de dados embutidas: {', '.join(an['chaves_json'][:25])}")
        resumo.append({"lote": l["id"], "achados": [c for c, _ in achados]})
    from collections import Counter
    cont = Counter(c for r in resumo for c in r["achados"])
    print(f"\n--- {nome}: {len(resumo)} página(s) lidas")
    for campo, n in cont.most_common():
        print(f"    {campo}: a página mostra em {n} de {len(resumo)} e o banco não tem")
    print(f"HTML salvo em: {pasta}")


def cmd_amostrar_lote(a):
    for nome in a.fonte:
        _amostrar_uma(a, nome)


def cmd_nova_fonte(a):
    from .inspecionar import nova_fonte
    arq = nova_fonte(a.url, [u.upper() for u in a.uf], a.nome)
    print(f"Criado: {arq}")


def cmd_catalogo(a):
    """Catálogo de cobertura: leiloeiros validados, comitentes (bancos/órgãos) e fontes oficiais."""
    from datetime import date
    from pathlib import Path

    from . import catalogo as cat
    from .http import Cliente

    leiloeiros = cat.ler(cat.ARQ_LEILOEIROS, cat.COL_LEILOEIROS)
    comitentes = cat.ler(cat.ARQ_COMITENTES, cat.COL_COMITENTES)
    falsos = {f["dominio"] for f in cat.ler(cat.ARQ_FALSOS, cat.COL_FALSOS)}
    ids_fontes = set(registro.carregar())
    acao = a.acao

    if acao == "importar":
        regs = cat.ler_lista_oficial(Path(a.arquivo))
        r = cat.importar_lista_oficial(regs, a.junta, (a.uf or "").upper(), leiloeiros)
        oficiais = cat.ler(cat.ARQ_OFICIAIS, cat.COL_OFICIAIS)
        for o in oficiais:
            if o["nome"] == a.junta:
                o["importado_em"] = date.today().isoformat()
        cat.gravar(cat.ARQ_OFICIAIS, oficiais, cat.COL_OFICIAIS)
        cat.gravar(cat.ARQ_LEILOEIROS, leiloeiros, cat.COL_LEILOEIROS)
        print(f"{r.lidos} registros lidos de {a.arquivo}: {r.validados_existentes} já no catálogo (agora validados), "
              f"{r.novos} novos. Próximo passo: python -m coletor catalogo verificar")
    elif acao == "sites-falsos":
        novos = {cat.dominio(l.strip()) for l in Path(a.arquivo).read_text(encoding="utf-8").splitlines() if l.strip()}
        linhas = cat.ler(cat.ARQ_FALSOS, cat.COL_FALSOS)
        hoje = date.today().isoformat()
        for d in sorted(novos - falsos):
            linhas.append({"dominio": d, "fonte": a.fonte or Path(a.arquivo).name, "incluido_em": hoje})
        cat.gravar(cat.ARQ_FALSOS, linhas, cat.COL_FALSOS)
        marcados = cat.aplicar_sites_falsos(leiloeiros, falsos | novos)
        cat.gravar(cat.ARQ_LEILOEIROS, leiloeiros, cat.COL_LEILOEIROS)
        print(f"{len(novos - falsos)} domínio(s) adicionados à lista de sites falsos; {len(marcados)} leiloeiro(s) marcados como suspeitos.")
    elif acao == "verificar":
        with Cliente(intervalo=1) as cli:
            feitos = cat.verificar_sites(leiloeiros, cli, limite=a.limite, todos=a.todos, falsos=falsos,
                                          paralelo=a.paralelo, reforcar=a.reforcar)
        cat.gravar(cat.ARQ_LEILOEIROS, leiloeiros, cat.COL_LEILOEIROS)
        for id_, v in feitos:
            print(f"  {id_:<32} {'no ar' if v.no_ar else 'FORA DO AR':<10} imóveis: {v.faz_imoveis:<11} "
                  f"plataforma: {v.plataforma or '-':<10} ({v.detalhe})")
        print(f"{len(feitos)} site(s) verificados.")
    elif acao == "criar-fontes":
        criados = cat.criar_fontes(leiloeiros, ids_fontes, config.pasta_fontes, incluir_pendentes=a.incluir_pendentes)
        cat.gravar(cat.ARQ_LEILOEIROS, leiloeiros, cat.COL_LEILOEIROS)
        print(f"{len(criados)} fonte(s) criada(s) em fontes/leiloeiros/: {', '.join(criados) or '-'}")
    elif acao == "oficiais":
        linhas = [[o["tipo"], o["nome"], o["uf"], o["importado_em"] or "-", o["url"][:70]]
                  for o in cat.ler(cat.ARQ_OFICIAIS, cat.COL_OFICIAIS)]
        _tabela(linhas, ["tipo", "fonte oficial", "uf", "importado em", "url"])
    else:  # cobertura
        c = cat.cobertura(leiloeiros, comitentes, ids_fontes)
        print(f"Leiloeiros no catálogo: {c['leiloeiros']} | validados: {c['validados']} | pendentes: {c['pendentes']} "
              f"| suspeitos: {c['suspeitos']}")
        print(f"Trabalham com imóveis: {c['fazem_imoveis']} | a verificar: {c['a_verificar']} | com fonte ativa: {c['com_fonte']}")
        print(f"Comitentes (bancos/órgãos): {c['comitentes']} | com fonte própria: {c['comitentes_com_fonte']}")
        if c["imoveis_sem_fonte"]:
            print(f"Fazem imóveis e ainda sem fonte ({len(c['imoveis_sem_fonte'])}): {', '.join(c['imoveis_sem_fonte'][:15])}")
        _tabela([[uf, d["leiloeiros"], d["imoveis"], d["com_fonte"]] for uf, d in c["por_uf"].items()],
                ["uf", "leiloeiros", "fazem imóveis", "com fonte"])


def cmd_sondar(a):
    from collections import Counter

    from .registro import carregar
    from .sondagem import sondar
    todas = carregar()
    if a.ids:
        escolhidas = [todas[i] for i in a.ids]
    else:  # só as fontes ativas que hoje não têm nenhum lote ativo (a lista que importa)
        with conectar() as conn, conn.cursor() as cur:
            cur.execute("""select f.id from fonte f where f.ativa and f.id not like 'caixa%%'
                           and not exists (select 1 from lote l where l.fonte_id = f.id and l.status = 'ativo')""")
            ids = {r["id"] for r in cur.fetchall()}
        escolhidas = [f for i, f in todas.items() if i in ids]
    print(f"Sondando {len(escolhidas)} fonte(s)...")
    res = sondar(escolhidas)
    c = Counter(r["veredito"] for r in res)
    print("Resumo:", ", ".join(f"{k}: {v}" for k, v in c.most_common()))
    pl = Counter(r["plataforma"] or "(não reconhecida)" for r in res)
    print("Plataformas:", ", ".join(f"{k}: {v}" for k, v in pl.most_common(12)))
    _tabela([[r["fonte"][:38], r["veredito"], r["plataforma"], r["links_lote"], r["texto_util"], r["status_http"], r["detalhe"][:50]]
             for r in sorted(res, key=lambda x: (x["veredito"], x["fonte"]))],
            ["fonte", "veredito", "plataforma", "links", "texto", "http", "obs"])


def _diagnosticar(fonte, cli):
    """Quem está barrando? Faz UMA requisição simples à primeira URL da fonte e mostra os cabeçalhos da resposta."""
    req = fonte.get("requisicao") or {}
    url = req.get("pagina_token") or req.get("url") or (fonte.get("inicio") or [fonte.get("site")])[0]
    if isinstance(url, list):
        url = url[0]
    params = {k: (1 if v == "{pagina}" else v) for k, v in (req.get("params") or {}).items()} if req.get("metodo", "GET").upper() == "GET" else None
    try:
        r = cli.http.get(url, params=params, headers=req.get("cabecalhos"))
        h = {k: v for k, v in r.headers.items() if k.lower() in ("server", "via", "cf-ray", "x-amzn-errortype", "x-amz-apigw-id",
                                                                   "x-cache", "x-akamai-request-id", "x-sucuri-id", "x-iinfo")}
        print(f"   diagnóstico: HTTP {r.status_code} em {url[:90]} | cabeçalhos: {h} | corpo: {r.text[:160]!r}")
    except Exception as e:
        print(f"   diagnóstico: falhou ({type(e).__name__}: {str(e)[:120]})")


def cmd_testar(a):
    """Roda o leitor de cada fonte SEM gravar nada no banco e mostra quantos imóveis ele encontra (sem IA)."""
    from .adaptadores import TIPOS, Automatico
    from .http import Cliente
    from .normalizar import normalizar
    from .registro import carregar
    todas = carregar()
    for fid in a.ids:
        f = todas.get(fid)
        if not f:
            print(f"## {fid}: fonte não encontrada")
            continue
        print(f"## {fid} ({f['tipo']})")
        cli = Cliente(intervalo=f.get("intervalo_segundos"), cabecalhos=f.get("cabecalhos"),
                      verificar_tls=f.get("verificar_tls", True))
        try:
            ad = TIPOS[f["tipo"]](f, cli, conn=None)
            if f["tipo"] == "wordpress_rest":  # só a lista (os detalhes usam o cache do banco, que o teste não toca)
                itens = []
                for it in ad._itens():
                    itens.append(it)
                    if len(itens) >= a.max:
                        break
                print(f"   => lista lida: {len(itens)} item(ns) (limite {a.max}); ex.: {[i.get('link') for i in itens[:2]]}"
                      + (f"; avisos: {ad.erros[:3]}" if ad.erros else ""))
                if not itens:
                    _diagnosticar(f, cli)
                continue
            if isinstance(ad, Automatico):  # só o caminho sem IA (preset de plataforma)
                brutos = ad._tentar_preset()
                if not brutos:
                    print("   preset de plataforma não se aplica; testando a leitura sem IA (JSON embutido)...")
                    brutos, st = ad.testar_sem_ia(a.max)
                    print(f"   links de lote achados: {st['links']} | lidos sem IA: {st['lidos']} | "
                          f"pulados (não é imóvel): {st['nao_imovel']} | eventos ignorados: {st.get('evento', 0)} | link caiu na home (lote fora do ar): {st.get('fora_do_ar', 0)} | precisariam de IA: {st['precisaria_ia']} | erros: {st['erro']}")
                    for u, m in ad.motivos_ia[:8]:
                        print(f"   precisaria de IA: {u[:110]} -> {m}")
            else:
                brutos = []
                for b in ad.coletar():
                    brutos.append(b)
                    if len(brutos) >= a.max:
                        break
            n = 0
            for b in brutos:
                try:
                    l = normalizar(b, ad.padroes)
                except Exception as e:
                    print(f"   lote inválido {b.id_externo}: {e}")
                    continue
                n += 1
                if n <= 2:
                    print(f"   ex.: {l.id_externo} | {l.tipo} | {l.cidade}/{l.uf} | R$ {l.lance_minimo} | {l.data_praca1} | {l.url}")
            print(f"   => {n} imóvel(is) lido(s) (limite {a.max})" + (f"; avisos: {ad.erros[:3]}" if ad.erros else ""))
            if n == 0:
                _diagnosticar(f, cli)
        except Exception as e:
            print(f"   ERRO: {type(e).__name__}: {str(e)[:200]}")
            _diagnosticar(f, cli)
        finally:
            cli.fechar()


def cmd_geocodificar(a):
    from .geocodificar import Geocodificador
    with conectar() as conn:
        r = Geocodificador(conn).executar(a.limite, a.max_segundos)
    print(f"No endereço: {r['endereco']} | na rua: {r['rua']} | no bairro: {r['bairro']} | na cidade: {r['cidade']} | sem resultado: {r['falhou']} | refinados do centro da cidade para endereço/bairro: {r['refinados']}")


def cmd_extrair_local(a):
    """Preenche cidade/UF, bairro e rua dos imóveis já gravados a partir do título/descrição do lote (ensaio por padrão)."""
    from collections import Counter

    from .localidade import cidade_uf_do_texto, extrair_local
    from .normalizar import limpar, nome_lugar
    ganho_b, ganho_e, ganho_c, amostra = Counter(), Counter(), Counter(), []
    mudancas: list[tuple] = []
    with conectar() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select i.id, i.bairro, i.endereco, i.cidade, i.uf, l.fonte_id, l.titulo, l.descricao
                   from imovel i
                   join lateral (select l.* from lote l where l.imovel_id = i.id and l.status in ('ativo','suspenso') order by l.id limit 1) l on true
                   where i.bairro is null or i.endereco is null or length(i.endereco) > 100 or i.cidade is null or i.uf is null
                   order by i.id"""
            )
            linhas = cur.fetchall()
        for r in linhas:
            cidade, uf = r["cidade"], r["uf"]
            if not cidade:  # mesma regra do coletor: o "Cidade/UF" do título vale, inclusive sobre uma UF errada
                cid_t, uf_t = cidade_uf_do_texto(limpar(r["titulo"]), limpar(r["descricao"]))
                if cid_t:
                    cidade, uf = nome_lugar(cid_t), uf_t
                elif uf_t and not uf:
                    uf = uf_t
            bairro, endereco = extrair_local(limpar(r["titulo"]), limpar(r["descricao"]), r["endereco"], r["bairro"], cidade, uf)
            bairro = nome_lugar(bairro)
            if bairro == r["bairro"] and endereco == r["endereco"] and cidade == r["cidade"] and uf == r["uf"]:
                continue
            if bairro != r["bairro"]:
                ganho_b[r["fonte_id"]] += 1
            if endereco != r["endereco"]:
                ganho_e[r["fonte_id"]] += 1
            if cidade != r["cidade"] or uf != r["uf"]:
                ganho_c[r["fonte_id"]] += 1
            # id, cidade, uf, bairro, endereço, e se o lugar mudou (ponto no mapa errado: refazer o geocode)
            mudancas.append((cidade, uf, bairro, endereco, cidade != r["cidade"] or uf != r["uf"], r["id"]))
            if len(amostra) < 25 and (len(mudancas) % 40 == 1):
                amostra.append((r["fonte_id"], cidade, uf, bairro, endereco))
        print(f"{len(linhas)} imóveis com cidade, UF, bairro ou rua faltando; {len(mudancas)} seriam completados.")
        for fonte in sorted(set(ganho_b) | set(ganho_e) | set(ganho_c), key=lambda f: -(ganho_b[f] + ganho_e[f] + ganho_c[f])):
            print(f"  {fonte}: cidade/UF +{ganho_c[fonte]} | bairro +{ganho_b[fonte]} | rua +{ganho_e[fonte]}")
        for f, c, u, b, e in amostra:
            print(f"   ex. [{f}] {c}/{u}: bairro={b!r} rua={e!r}")
        if not a.aplicar:
            print("Ensaio: nada foi gravado. Rode com --aplicar para gravar.")
            return
        with conn.cursor() as cur:
            for k in range(0, len(mudancas), 1000):
                cur.executemany(
                    """update imovel set cidade = %s, uf = %s, bairro = %s, endereco = %s, atualizado_em = now(),
                              geom = case when %s then null else geom end, geo_precisao = case when %s then null else geo_precisao end
                       where id = %s""",
                    [(c, u, b, e, mud, mud, i) for c, u, b, e, mud, i in mudancas[k:k + 1000]],
                )
                conn.commit()
        print("Gravado. Rode `python -m coletor geocodificar` para pôr esses imóveis no bairro/rua e `python -m coletor atualizar-busca`.")


def padronizar_comitentes(conn) -> int:
    """Aplica as regras atuais de comitente aos lotes que já estão no banco (sem precisar reler os sites)."""
    from .normalizar import LEILOEIRO_INDEPENDENTE, SEM_COMITENTE, SEM_COMITENTE_JUDICIAL, comitente, comitente_final, mesmo_nome
    from .registro import carregar
    individuais = [i for i, f in carregar().items() if f.get("leiloeiro_individual")]
    n = 0
    with conn.cursor() as cur:
        # 1) nomes já gravados: reescreve com a grafia padrão (tribunais, maiúsculas) ou descarta título de leilão ("SOLD")
        cur.execute("select distinct comitente from lote where comitente is not null")
        for r in cur.fetchall():
            antigo = r["comitente"]
            if antigo in (SEM_COMITENTE, SEM_COMITENTE_JUDICIAL):
                continue
            novo = comitente(antigo)
            if novo == antigo:
                continue
            cur.execute("update lote set comitente = %s where comitente = %s", (novo, antigo))  # novo None → recalculado abaixo
            n += cur.rowcount
        # 2) sem comitente, com o valor padrão antigo, ou tribunal deduzido pela UF (regra descartada) nas fontes de plataforma:
        #    passa a valer o nome de onde o leilão acontece (a fonte), ou o vendedor citado no texto
        cur.execute("""select l.id, l.titulo, l.descricao, l.comitente, f.nome fonte, f.id fonte_id
                       from lote l join fonte f on f.id = l.fonte_id
                       where l.comitente is null or l.comitente in (%s, %s)
                          or (f.nome ilike '%%Lance%%' and (l.comitente ilike 'Tribunal de Justi%%' or l.comitente ilike 'Justi%%'))""",
                    (SEM_COMITENTE, SEM_COMITENTE_JUDICIAL))
        for r in cur.fetchall():
            novo = comitente_final(None, (r["titulo"], r["descricao"]),
                                   LEILOEIRO_INDEPENDENTE if r["fonte_id"] in individuais else r["fonte"])
            if novo != r["comitente"]:
                cur.execute("update lote set comitente = %s where id = %s", (novo, r["id"]))
                n += 1
        # 3) leiloeiros individuais: o nome da fonte (gravado antes desta regra, ou reescrito no passo 1 com "da/de/dos" em
        #    minúscula) passa a ser o rótulo agrupado. Compara sem diferença de maiúsculas/acento: "Gabriel Silva Da Rosa"
        #    (cadastro da fonte) e "Gabriel Silva da Rosa" (como ficou no lote) são a mesma pessoa.
        if individuais:
            cur.execute("select id, nome from fonte where id = any(%s)", (individuais,))
            nomes = {r["id"]: r["nome"] for r in cur.fetchall()}
            cur.execute("""select distinct fonte_id, comitente from lote
                           where fonte_id = any(%s) and comitente is not null and comitente <> %s""",
                        (individuais, LEILOEIRO_INDEPENDENTE))
            for r in cur.fetchall():
                if mesmo_nome(r["comitente"], nomes.get(r["fonte_id"])):
                    cur.execute("update lote set comitente = %s where fonte_id = %s and comitente = %s",
                                (LEILOEIRO_INDEPENDENTE, r["fonte_id"], r["comitente"]))
                    n += cur.rowcount
    conn.commit()
    return n


def padronizar_cidades(conn) -> int:
    """Uma grafia por cidade ("Sao Paulo", "SÃO PAULO" → "São Paulo"), escolhida entre as que já estão no banco:
    primeiro a acentuada, depois a que não é toda maiúscula/minúscula, depois a mais usada. Só mexe na ficha
    (imovel); o histórico dos lotes fica como veio da fonte."""
    with conn.cursor() as cur:
        cur.execute("""select uf, cidade, count(*) n from imovel
                       where uf is not null and cidade is not null group by uf, cidade""")
        grupos: dict[tuple, list] = {}
        for r in cur.fetchall():
            grupos.setdefault((r["uf"], simplificar(r["cidade"])), []).append((r["cidade"], r["n"]))
        total = 0
        for (uf, _), grafias in grupos.items():
            if len(grafias) < 2:
                continue
            melhor = max(grafias, key=lambda g: (
                sem_acento(g[0]) != g[0], not (g[0].isupper() or g[0].islower()), g[1], g[0]))[0]
            cur.execute("update imovel set cidade = %s where uf = %s and cidade = any(%s)",
                        (melhor, uf, [g for g, _ in grafias if g != melhor]))
            total += cur.rowcount
    conn.commit()
    return total


def cmd_reter_historico(a):
    from . import retencao
    with conectar() as conn:
        migrar(conn)
        p = retencao.previa(conn, a.dias)
        print(f"Fora do leilão há mais de {a.dias} dias: {p['lotes']} lotes, {p['leituras']} leituras "
              f"({p['bytes_snapshot'] / 1e6:.0f} MB de snapshots) viram {p['lotes']} linhas-resumo.")
        if not a.aplicar:
            print("Ensaio: nada foi alterado. Rode de novo com --aplicar para resumir e apagar essas leituras.")
            return
        r = retencao.aplicar(conn, a.dias, a.por_lote, a.limite)
        print(f"Feito: {r['lotes']} lotes resumidos, {r['leituras']} leituras apagadas.")
        print("O espaço liberado é reaproveitado pelas próximas leituras; o arquivo só encolhe com VACUUM FULL.")


def cmd_deduplicar_historico(a):
    from . import retencao
    with conectar() as conn:
        migrar(conn)
        p = retencao.previa_repetidos(conn)
        for campo, v in p["campos"].items():
            print(f"  {campo}: {v['n']} cópias repetidas ({v['bytes'] / 1e6:.1f} MB)")
        print(f"Total: {p['bytes'] / 1e6:.0f} MB de cópias iguais à leitura anterior. Nenhuma informação se perde.")
        if not a.aplicar:
            print("Ensaio: nada foi alterado. Rode de novo com --aplicar para remover (faça com folga de espaço no banco).")
            return
        r = retencao.deduplicar(conn, a.por_lote, a.vacuo_a_cada, a.limite,
                                avisar=lambda t: print(f"  {t['lotes']} lotes, {t['leituras']} leituras ajustadas", flush=True))
        print(f"Feito: {r['leituras']} leituras ajustadas em {r['lotes']} lotes.")


def cmd_classificar(a):
    from .classificar import Classificador
    with conectar() as conn:
        migrar(conn)
        print(f"{padronizar_comitentes(conn)} lotes com comitente padronizado")
        print(f"{padronizar_cidades(conn)} imóveis com o nome da cidade padronizado")
        r = Classificador(conn).executar(a.limite)
        atualizar_busca(conn)  # a busca do site lê uma cópia pronta: sem isto as tags novas só aparecem na próxima coleta
    print(f"{r['imoveis']} imóveis lidos, {r['alterados']} com tags novas | airbnb: {r['airbnb']} | praia: {r['praia']} | "
          f"cidade litorânea: {r['litoral']} | turístico: {r['turistico']} | universitário: {r['universitario']}")
    print("Busca atualizada.")


# US$ por milhão de tokens (entrada, saída). Fonte: página de preços da API da Anthropic; confira se mudar de modelo.
PRECOS_LLM = {"claude-haiku-5-5": (0.10, 0.50), "claude-haiku-4-5": (1.00, 5.00)}


def cmd_custo_llm(a):
    with conectar() as conn, conn.cursor() as cur:
        migrar(conn)
        cur.execute(
            """select origem, modelo, sum(chamadas) chamadas, sum(tokens_entrada) ent, sum(tokens_saida) sai, min(dia) desde
               from llm_uso_tokens where dia >= (now() at time zone 'America/Sao_Paulo')::date - %s
               group by 1, 2 order by 1, 2""", (a.dias,))
        linhas = cur.fetchall()
    if not linhas:
        print(f"Nada registrado nos últimos {a.dias} dias (o registro começa depois que o PR dos tokens entra no ar).")
        return
    total = 0.0
    for r in linhas:
        pe, ps = PRECOS_LLM.get(r["modelo"], (None, None))
        usd = (r["ent"] * pe + r["sai"] * ps) / 1_000_000 if pe is not None else None
        total += usd or 0
        custo = f"US$ {usd:.4f} (R$ {usd * a.cambio:.2f})" if usd is not None else "modelo sem preço na tabela PRECOS_LLM"
        print(f"{r['origem']:8} {r['modelo']:18} {r['chamadas']:>7} chamadas | {r['ent']:>11,} tokens de entrada | {r['sai']:>9,} de saída | {custo}")
    print(f"Total: US$ {total:.4f} (R$ {total * a.cambio:.2f}) desde {min(r['desde'] for r in linhas)}")


def cmd_referencia_universidades(a):
    from .referencia_osm import gerar
    n = gerar(a.saida)
    print(f"{n} universidades gravadas em {a.saida}")


def cmd_status(_):
    with conectar() as conn, conn.cursor() as cur:
        cur.execute("""select
            (select count(*) from fonte where ativa) fontes,
            (select count(*) from lote where status in ('ativo','suspenso')) lotes_ativos,
            (select count(*) from vw_busca) imoveis_ativos,
            (select count(*) from vw_busca where lat is not null) no_mapa,
            (select count(*) from leitura) leituras""")
        r = cur.fetchone()
    print(f"Fontes ativas: {r['fontes']} | lotes ativos: {r['lotes_ativos']} | imóveis únicos: {r['imoveis_ativos']} "
          f"(no mapa: {r['no_mapa']}) | leituras no histórico: {r['leituras']}")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="coletor", description="Coletor do Farol do Leilão")
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("migrar", help="cria/atualiza as tabelas do banco").set_defaults(f=cmd_migrar)
    sub.add_parser("fontes", help="lista as fontes e o estado de cada uma").set_defaults(f=cmd_fontes)
    s = sub.add_parser("custo-llm", help="custo real da IA (tokens registrados) por origem e modelo")
    s.add_argument("--dias", type=int, default=30)
    s.add_argument("--cambio", type=float, default=5.15, help="R$ por US$ (padrão 5,15)")
    s.set_defaults(f=cmd_custo_llm)
    sub.add_parser("atualizar-busca", help="refaz a tabela pronta da busca").set_defaults(f=cmd_atualizar_busca)
    s = sub.add_parser("coletar", help="coleta uma ou mais fontes")
    s.add_argument("ids", nargs="*")
    s.add_argument("--todas", action="store_true")
    s.add_argument("--locais", action="store_true", help="só as fontes marcadas com `coleta: local` (bloqueiam o GitHub)")
    s.add_argument("--limite-minutos", type=int, default=0,
                   help="não inicia fonte nova depois desse prazo (0 = sem prazo)")
    s.add_argument("--tipo", help="só fontes deste tipo de adaptador")
    s.add_argument("--arquivo", help="planilha (xlsx/csv) baixada à mão, para fontes `tipo: planilha`")
    s.set_defaults(f=cmd_coletar)
    s = sub.add_parser("inspecionar", help="analisa um site para decidir como coletar")
    s.add_argument("url")
    s.add_argument("--sem-navegador", action="store_true")
    s.set_defaults(f=cmd_inspecionar)
    s = sub.add_parser("amostrar-lote", help="baixa poucas páginas de lote de uma fonte e mostra o que a página tem e o banco não")
    s.add_argument("fonte", nargs="+", help="uma ou mais fontes (ex.: santander-imoveis portal-zuk caixa-rj)")
    s.add_argument("--n", type=int, default=3)
    s.set_defaults(f=cmd_amostrar_lote)
    s = sub.add_parser("sondar", help="diz por que as fontes sem lotes estão vazias (sem IA)")
    s.add_argument("ids", nargs="*")
    s.set_defaults(f=cmd_sondar)
    s = sub.add_parser("testar", help="roda o leitor de fontes sem gravar no banco e conta os imóveis")
    s.add_argument("ids", nargs="+")
    s.add_argument("--max", type=int, default=300)
    s.set_defaults(f=cmd_testar)
    s = sub.add_parser("nova-fonte", help="cria YAML automático para um site")
    s.add_argument("url")
    s.add_argument("--uf", nargs="+", default=["DF"])
    s.add_argument("--nome")
    s.set_defaults(f=cmd_nova_fonte)
    s = sub.add_parser("catalogo", help="cobertura: leiloeiros validados, bancos e fontes oficiais")
    cs = s.add_subparsers(dest="acao")
    cs.add_parser("cobertura", help="resumo da cobertura (padrão)")
    cs.add_parser("oficiais", help="lista as fontes oficiais de leiloeiros (juntas, tribunais)")
    x = cs.add_parser("importar", help="importa lista oficial de leiloeiros (CSV, XLSX ou PDF)")
    x.add_argument("arquivo")
    x.add_argument("--junta", required=True, help="ex.: JUCIS-DF, JUCESP, TJRJ")
    x.add_argument("--uf", help="UF da lista, se o arquivo não tiver")
    x = cs.add_parser("sites-falsos", help="importa domínios denunciados como golpe (um por linha)")
    x.add_argument("arquivo")
    x.add_argument("--fonte", help="de onde veio a lista (ex.: FENALEI)")
    x = cs.add_parser("verificar", help="abre o site de cada leiloeiro: no ar? faz imóveis? plataforma?")
    x.add_argument("--limite", type=int, default=200)
    x.add_argument("--todos", action="store_true", help="reverifica também os já verificados")
    x.add_argument("--paralelo", type=int, default=12, help="quantos sites verificar ao mesmo tempo")
    x.add_argument("--reforcar", action="store_true",
                    help="segunda passada: só quem não confirmou site_no_ar=sim, com navegador headless de reforço")
    x = cs.add_parser("criar-fontes", help="cria YAML para leiloeiros que fazem imóveis e ainda não têm fonte")
    x.add_argument("--incluir-pendentes", action="store_true", help="inclui os ainda não validados em lista oficial")
    s.set_defaults(f=cmd_catalogo, acao="cobertura")
    s = sub.add_parser("geocodificar", help="põe no mapa os imóveis sem coordenada")
    s.add_argument("--limite", type=int, default=100000)
    s.add_argument("--max-segundos", type=float, default=1200, help="tempo máximo da rodada (o Nominatim público aceita 1 consulta por segundo)")
    s.set_defaults(f=cmd_geocodificar)
    s = sub.add_parser("extrair-local", help="completa bairro e rua dos imóveis já gravados a partir do título e da descrição (ensaio por padrão)")
    s.add_argument("--aplicar", action="store_true", help="grava de verdade (sem isto, só mostra o que seria feito)")
    s.set_defaults(f=cmd_extrair_local)
    s = sub.add_parser("reter-historico", help="troca as leituras de lotes fora do leilão há mais de N dias por um resumo (ensaio por padrão)")
    s.add_argument("--dias", type=int, default=90)
    s.add_argument("--aplicar", action="store_true", help="resume e apaga de verdade (sem isto, só mostra o que seria feito)")
    s.add_argument("--por-lote", type=int, default=2000, help="lotes por transação")
    s.add_argument("--limite", type=int, default=None, help="máximo de lotes nesta execução")
    s.set_defaults(f=cmd_reter_historico)
    s = sub.add_parser("deduplicar-historico", help="tira das leituras os campos (descrição, fotos, dados) iguais à leitura anterior; sem perda (ensaio por padrão)")
    s.add_argument("--aplicar", action="store_true", help="remove de verdade (sem isto, só mostra o que seria feito)")
    s.add_argument("--por-lote", type=int, default=500, help="lotes por transação")
    s.add_argument("--vacuo-a-cada", type=int, default=10, help="roda vacuum a cada N transações")
    s.add_argument("--limite", type=int, default=None, help="máximo de lotes nesta execução")
    s.set_defaults(f=cmd_deduplicar_historico)
    s = sub.add_parser("classificar", help="calcula as tags de investimento (airbnb, praia, turístico, universitário), sem IA")
    s.add_argument("--limite", type=int, default=None, help="só os N primeiros imóveis (teste)")
    s.set_defaults(f=cmd_classificar)
    s = sub.add_parser("referencia-universidades", help="baixa as universidades do Brasil do OpenStreetMap (uma vez; não usa o banco)")
    s.add_argument("--saida", default="coletor/dados_ref/universidades.json")
    s.set_defaults(f=cmd_referencia_universidades)
    sub.add_parser("status", help="números gerais da base").set_defaults(f=cmd_status)
    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
