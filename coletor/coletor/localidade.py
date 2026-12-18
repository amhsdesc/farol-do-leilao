"""Limpa bairro, rua e título dos imóveis para o geocodificador achar o lugar.

Os nomes vêm sujos das fontes: "Jd N Sra Auxiliadora", "Setor Meireles (Santa Maria)", "RUA X, N. SN, LT 01 QD 66".
O Nominatim procura texto livre e se perde com isso; aqui sobra só o que ele entende.
"""
from __future__ import annotations

import re
import unicodedata

ABREV = {
    "jd": "jardim", "jdm": "jardim", "vl": "vila", "vla": "vila", "pq": "parque", "parq": "parque",
    "lot": "loteamento", "loteam": "loteamento", "res": "residencial", "resid": "residencial",
    "conj": "conjunto", "cj": "conjunto", "hab": "habitacional", "habit": "habitacional",
    "sta": "santa", "sto": "santo", "dist": "distrito", "ind": "industrial", "cid": "cidade",
    "chac": "chacara", "chacs": "chacaras", "faz": "fazenda", "pca": "praca", "jd.": "jardim",
}
# nomes que não localizam nada sozinhos
GENERICOS = {"centro", "centro historico", "zona rural", "rural", "area rural", "bairro", "nao informado", "unknown", "setor", "zona", "distrito"}
PREFIXOS = ("loteamento ", "conjunto habitacional ", "residencial ", "conjunto ", "condominio ")
VIAS = {"r": "Rua", "rua": "Rua", "av": "Avenida", "avenida": "Avenida", "tv": "Travessa", "travessa": "Travessa", "est": "Estrada",
        "estr": "Estrada", "estrada": "Estrada", "rod": "Rodovia", "rodovia": "Rodovia", "al": "Alameda", "alameda": "Alameda",
        "pca": "Praça", "praca": "Praça", "praça": "Praça", "largo": "Largo", "servidao": "Servidão", "beco": "Beco", "via": "Via"}


def sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _expandir(nome: str) -> str:
    nome = re.sub(r"\bn\.?\s*sra\.?\b", "Nossa Senhora", nome, flags=re.I)
    nome = re.sub(r"\bn\.?\s*s\.?\s*(de|do|da)\b", r"Nossa Senhora \1", nome, flags=re.I)
    return " ".join(ABREV[p.lower().rstrip(".")].capitalize() if p.lower().rstrip(".") in ABREV else p for p in nome.split()).strip()


def _sem_sufixo_numerico(nome: str) -> str:
    # "Parque da Barragem Setor 11", "Vila Divineia Set A", "Jardim do Inga Gleba B", "Lotenamento X Etapa 2"
    nome = re.sub(r"\s+(setor|set|gleba|etapa|fase|quadra|qd)\s+[a-z0-9]{1,3}\s*$", "", nome, flags=re.I)
    nome = re.sub(r"\s+(i{1,3}|iv|v|vi{0,3}|ix|x|\d{1,2}[a-z]?)\s*$", "", nome, flags=re.I) if len(nome.split()) > 2 else nome
    return nome.strip(" -,.")


def variantes_bairro(bairro: str | None) -> list[str]:
    """Nomes para tentar, do mais específico ao mais geral: o bairro limpo, o 'pai' entre parênteses (distrito ou região
    administrativa) e o nome sem prefixo de loteamento. Genéricos ('Centro') não entram."""
    if not bairro or not bairro.strip():
        return []
    pai = None
    m = re.search(r"\(([^)]+)\)\s*$", bairro)
    if m:
        pai = m.group(1).strip()
    base = re.sub(r"\([^)]*\)", " ", bairro)
    saida: list[str] = []

    def add(n: str | None):
        if not n:
            return
        n = re.sub(r"\s+", " ", _expandir(n)).strip(" -,.")
        if len(n) < 3 or "<" in n or sem_acento(n).lower() in GENERICOS:
            return
        if n.lower() not in (s.lower() for s in saida):
            saida.append(n)

    limpo = _sem_sufixo_numerico(_expandir(base))
    add(limpo)
    add(pai)
    low = sem_acento(limpo).lower()
    for pre in PREFIXOS:
        if low.startswith(pre) and len(limpo.split()) > len(pre.split()):
            add(limpo[len(pre):])
            break
    return saida


def via_e_numero(endereco: str | None) -> tuple[str | None, str | None]:
    """('Rua Arthur Napoleao', '602') a partir de 'RUA ARTHUR NAPOLEAO, N. 602, LT 01 QD 66, Bom Retiro'.
    Só devolve rua de verdade (rua, avenida, estrada...): 'QUADRA QR 412' não é um nome que o mapa conheça."""
    if not endereco:
        return None, None
    primeiro = endereco.split(",")[0].strip()
    palavras = primeiro.split()
    if len(palavras) < 2:
        return None, None
    tipo = VIAS.get(sem_acento(palavras[0]).lower().rstrip("."))
    if not tipo:
        return None, None
    nome = " ".join(palavras[1:])
    numero = None
    m = re.search(r"\b(?:n\.?|n[ºo°])\s*(\d{1,5})\b", endereco, flags=re.I) or re.search(r",\s*(\d{1,5})\s*(?:,|$)", endereco)
    if m and m.group(1) != "0":
        numero = m.group(1)
    return f"{tipo} {nome.title()}", numero


_NAO_LUGAR = re.compile(
    r"\b(casa|apartamento|apto|loja|sala|terreno|lote|galpao|galpão|imovel|imóvel|predio|prédio|vaga|garagem|sitio|sítio|fazenda|chacara|chácara|"
    r"direitos?|leilao|leilão|desocupad[oa]|ocupad[oa]|comercial|residencial|edificio|edifício|ed\.|area|área|total|rural|cobertura|kitnet|flat|"
    r"galpões|judicial|extrajudicial|banco|brb|caixa)\b",
    re.I,
)


def localidades_do_titulo(titulo: str | None, cidade: str | None, uf: str | None) -> list[str]:
    """Lugar dito no título ('Casa em Ceilândia Norte - DF', 'Sala ..., Asa Norte, Brasília/DF') quando difere da cidade."""
    if not titulo or not uf:
        return []
    t = re.sub(r"\s*[-–/]\s*" + re.escape(uf) + r"\b.*$", "", titulo.strip(), flags=re.I)
    t = re.sub(r"\s*\|.*$", "", t)
    cand: list[str] = []
    m = re.search(r"\bem\s+([^,]+)$", t, flags=re.I) or re.search(r"\bem\s+([^,]+)", t, flags=re.I)
    if m:
        cand.append(m.group(1))
    partes = [p.strip() for p in t.split(",")]
    cand += partes[-2:]
    saida: list[str] = []
    nc = sem_acento(cidade or "").lower()
    for c in cand:
        c = re.sub(r"\s+", " ", c).strip(" -.")
        if not c or len(c) > 40 or len(c.split()) > 4 or re.search(r"\d|m²", c) or _NAO_LUGAR.search(c):
            continue
        if not c[0].isupper():
            continue
        if sem_acento(c).lower() == nc or sem_acento(c).lower() in GENERICOS or c.upper() == uf.upper():
            continue
        if c not in saida:
            saida.append(c)
    return saida[:2]
