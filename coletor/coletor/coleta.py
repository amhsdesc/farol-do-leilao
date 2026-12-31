"""Executa a coleta de uma fonte: adaptador → normalização → gravação com histórico."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from .adaptadores import TIPOS, ErroDeFonte
from .detalhe_pagina import CachePagina, LeitorDePagina
from .banco import conectar
from .config import config
from .http import Cliente
from .normalizar import lote_de_teste, normalizar
from .repositorio import Contadores, Repositorio

log = logging.getLogger(__name__)


def _desfazer(conn) -> None:
    """rollback que não derruba a coleta quando a conexão com o banco já caiu."""
    try:
        conn.rollback()
    except Exception:  # noqa: BLE001
        pass


def conexao_perdida(conn) -> bool:
    return bool(conn.closed or conn.broken)


PARADA_MAX_SEGUNDOS = 20  # conexão sem uso por mais que isso é testada antes de gravar


ESPERAS_RECONEXAO = (5, 15, 30, 60, 120)  # segundos entre tentativas: queda de rede/DNS costuma passar em minutos


def _conectar_com_tentativas():
    """Abre conexão nova; se a rede ou o DNS falhar na hora, tenta de novo em vez de perder a rodada inteira."""
    for i, espera in enumerate((*ESPERAS_RECONEXAO, None)):
        try:
            return conectar()
        except Exception as e:  # noqa: BLE001
            if espera is None:
                raise
            log.warning("Sem conexão com o banco (%s); nova tentativa em %ss (%d/%d).", str(e).splitlines()[0][:120], espera, i + 1, len(ESPERAS_RECONEXAO))
            time.sleep(espera)


def _viva_ou_nova(conn, abertas: list):
    """Devolve conn se ela responde; senão abre uma nova (guardada em `abertas` para fechar no fim).
    A leitura das páginas do site pode deixar a conexão parada por minutos e o banco a derruba."""
    try:
        if not conexao_perdida(conn):
            conn.execute("select 1")
            conn.commit()
            return conn
    except Exception:  # noqa: BLE001
        _desfazer(conn)
    nova = _conectar_com_tentativas()
    abertas.append(nova)
    log.warning("Conexão com o banco tinha caído; reaberta antes de gravar.")
    return nova


@dataclass
class Resultado:
    fonte_id: str
    status: str
    contadores: Contadores
    segundos: float
    mensagem: str | None


def executar(fonte: dict[str, Any], conn, cliente: Cliente | None = None, **kw_adaptador) -> Resultado:
    repo = Repositorio(conn)
    repo.sincronizar_fonte(fonte)
    fonte_id = fonte["id"]
    classe = TIPOS.get(fonte["tipo"])
    if not classe:
        raise ValueError(f"Tipo de adaptador desconhecido: {fonte['tipo']} (disponíveis: {', '.join(TIPOS)})")

    proprio = cliente is None
    if proprio:
        brutos = config.pasta_dados / "brutos" / fonte_id if fonte.get("salvar_brutos") else None
        cliente = Cliente(
            intervalo=fonte.get("intervalo_segundos"),
            salvar_brutos_em=brutos,
            cabecalhos=fonte.get("cabecalhos"),
            verificar_tls=fonte.get("verificar_tls", True),
        )

    execucao_id = repo.iniciar_execucao(fonte_id)
    ativos_antes = repo.ativos(fonte_id)
    c = Contadores()
    adaptador = classe(fonte, cliente, conn=conn, **kw_adaptador)
    inicio = time.monotonic()
    limite = float(fonte.get("max_segundos") or config.fonte_max_segundos)
    concluida, mensagem = False, None
    abertas: list = []  # conexões que abrimos aqui por a original ter caído; fechadas no fim
    atual, ultimo_uso = conn, time.monotonic()
    lotes = adaptador.coletar()
    leitor = cache_pg = None
    if fonte.get("detalhe_pagina"):  # completa cada lote com o que a página dele diz (sem IA; ver detalhe_pagina.py)
        cache_pg = CachePagina()
        leitor = LeitorDePagina(fonte, cliente, cache_pg)
        lotes = leitor.envolver(lotes)
    try:
        for bruto in lotes:
            if time.monotonic() - ultimo_uso > PARADA_MAX_SEGUNDOS:
                # a leitura das páginas do site deixa o banco parado por minutos: testa e reabre se preciso
                testada = _viva_ou_nova(atual, abertas)
                if testada is not atual:
                    if c.lidos:  # já gravamos lotes com a conexão antiga: o controle de "vistos" se perdeu
                        raise ErroDeFonte("Conexão com o banco perdida no meio da gravação; refazer na próxima rodada.")
                    atual, repo = testada, Repositorio(testada)
                    adaptador.conn = testada
                ultimo_uso = time.monotonic()
            if time.monotonic() - inicio > limite:
                # os lotes já lidos ficam gravados; execução vira "erro" e por isso nada é marcado como removido
                raise ErroDeFonte(f"Tempo esgotado ({limite:.0f}s) nesta fonte; coleta interrompida e retomada na próxima rodada.")
            try:
                lote = normalizar(bruto, adaptador.padroes)
                if lote_de_teste(lote.titulo):  # cadastro de teste do leiloeiro ("comitente para teste"): não é imóvel
                    continue
                repo.gravar(fonte_id, lote, execucao_id, c)
                ultimo_uso = time.monotonic()
            except Exception as e:  # um lote ruim não derruba a fonte
                _desfazer(atual)
                if conexao_perdida(atual):  # banco caiu: não adianta tentar os próximos lotes
                    raise ErroDeFonte(f"Conexão com o banco perdida: {e}") from e
                adaptador.registrar_erro(f"Lote {getattr(bruto, 'id_externo', '?')}: {e}")
        concluida = True
    except ErroDeFonte as e:
        mensagem = str(e)
        _desfazer(atual)
    except Exception as e:
        log.exception("Falha na fonte %s", fonte_id)
        mensagem = f"{type(e).__name__}: {e}"
        _desfazer(atual)
    finally:
        if cache_pg is not None:
            cache_pg.fechar()
        if proprio:
            cliente.fechar()
    if leitor is not None and (leitor.lidas or leitor.falhas):
        adaptador.avisos.append(f"páginas de lote: {leitor.lidas} lidas, {leitor.falhas} falhas")

    c.erros += len(adaptador.erros)
    if adaptador.erros:
        amostra = "; ".join(adaptador.erros[:5])
        mensagem = f"{mensagem + ' | ' if mensagem else ''}{len(adaptador.erros)} aviso(s): {amostra}"
    if adaptador.avisos:  # só informação: não conta como erro, então não bloqueia a remoção de lotes
        mensagem = f"{mensagem + ' | ' if mensagem else ''}{'; '.join(adaptador.avisos)}"
    try:
        # Testa a conexão de verdade: se o site demorou minutos para responder (ou deu timeout) sem entregar
        # lote nenhum, o banco derrubou a conexão parada e o flag `broken` só aparece no primeiro uso.
        if _viva_ou_nova(atual, abertas) is not atual or conexao_perdida(atual):
            # fecha a execução numa conexão nova, para não ficar "rodando" para sempre
            if c.lidos:  # já gravamos lotes com a conexão antiga: o controle de "vistos" se perdeu
                concluida = False
                mensagem = mensagem or "Conexão com o banco perdida durante a coleta."
            repo = Repositorio(abertas[-1])
        status = repo.finalizar_execucao(execucao_id, fonte_id, c, ativos_antes, concluida, mensagem)
    finally:
        for x in abertas:
            try:
                x.close()
            except Exception:  # noqa: BLE001
                pass
    return Resultado(fonte_id, status, c, time.monotonic() - inicio, mensagem)
