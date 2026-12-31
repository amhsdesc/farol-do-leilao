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
    primeiro = re.sub(r"\s+-\s+.*$", "", endereco.split(",")[0].strip())  # "RUA X 640 - BAIRRO" → "RUA X 640"
    numero_colado = None
    m0 = re.match(r"^(\S+\s+.+?)\s+(\d{1,5})(?:\s.*)?$", primeiro)  # "Rua Gentil de Ouro 615 Apto 107": número logo depois do nome
    if m0 and not re.search(r"\b(?:n\.?|n[ºo°])\s*\d", endereco, flags=re.I):
        primeiro, numero_colado = m0.group(1), m0.group(2)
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
    elif numero_colado and numero_colado != "0":
        numero = numero_colado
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


# ---------------------------------------------------------------- extração do texto (título, descrição, endereço)

TIPOS_VIA_RE = r"(?:Rua|R\.|Avenida|Av\.?|Travessa|Estrada|Rodovia|Alameda|Pra[çc]a|Largo|Servid[ãa]o|Beco)"
_IMOVEL = re.compile(
    r"\b(casa|casas|apartamento|apto|loja|sala|terreno|lote|galpao|galpão|imovel|imóvel|predio|prédio|vaga|garagem|sitio|sítio|fazenda|"
    r"direitos?|parte|fração|fracao|comercial|edificio|edifício|cobertura|kitnet|flat|bloco|quadra|conjunto|condom[ií]nio|loteamento|"
    r"cep|matr[ií]cula|centro novo)\b",
    re.I,
)


def _sem_html(t: str) -> str:
    t = re.sub(r"<\s*br\s*/?>|</p>|</h\d>|</li>", ". ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t.replace("&nbsp;", " ").replace("&amp;", "&")).strip()


def _valido(nome: str | None, cidade: str | None) -> str | None:
    if not nome:
        return None
    n = re.sub(r"^bairro:?\s+", "", re.sub(r"\s+", " ", nome), flags=re.I).strip(" -.,;:")
    if len(n) < 3 or len(n) > 40 or len(n.split()) > 5 or re.search(r"\d|m²|r\$", n, re.I):
        return None
    if _IMOVEL.search(n) or re.match(TIPOS_VIA_RE + r"\b", n, re.I):
        return None
    low = sem_acento(n).lower()
    if low in GENERICOS or (cidade and low == sem_acento(cidade).lower()):
        return None
    if n.upper() == n and len(n) <= 3:  # sigla (UF)
        return None
    return n


def bairro_do_texto(titulo: str | None, descricao: str | None, endereco: str | None, cidade: str | None, uf: str | None) -> str | None:
    """Bairro dito no texto, em padrões que se repetem entre leiloeiros. Sem certeza, devolve None."""
    desc = _sem_html(descricao or "")[:1500]
    nc = sem_acento(cidade or "").lower()
    # 1) "Apartamento 121 - Perdizes - São Paulo/SP", "Casa 377 m² - Jardim Carioca - Rio de Janeiro - RJ"
    for texto in (titulo, endereco):
        if not texto:
            continue
        partes = [re.sub(r"/\s*[A-Za-z]{2}\s*$", "", p).strip() for p in re.split(r"\s[-–]\s|\.\s", texto.split("|")[0])]
        for k, p in enumerate(partes):
            if k >= 1 and nc and sem_acento(p).lower() == nc:
                v = _valido(partes[k - 1], cidade)
                if v:
                    return v
                break
    # 2) "Bairro Araçá, Aurora/CE", "bairro Residencial Piteiras, em Pirenópolis"
    m = re.search(r"(?i:\bbairro):?\s+([A-ZÀ-Ú][\w'À-ú ]{2,38}?)(?=\s*[,.;(\-–]|\s+(?:em|no|na|de|CEP|do|da)\b|$)", desc)
    v = _valido(m.group(1), cidade) if m else None
    if v:
        return v
    # 3) "Endereço: Rua Tucuna, 270, Perdizes, São Paulo/SP": a vírgula antes de "Cidade/UF"
    if cidade and uf:
        for texto in (endereco, desc):
            m = re.search(r",\s*([^,.;]{3,40}?)\s*,\s*" + re.escape(cidade) + r"\s*[/(-]\s*" + re.escape(uf), texto or "", flags=re.I)
            v = _valido(m.group(1), cidade) if m else None
            if v:
                return v
    # 4) Santander: "RUA ONZE 100 - SETOR BREJO DO PINTO II"
    if endereco:
        m = re.search(r"\s-\s([^-,]+)$", endereco.strip())
        v = _valido(m.group(1), cidade) if m else None
        if v:
            return v
    # 5) Freitas: "Guarulhos-SP. Centro. Rua Felício Marcondes, 388" / "Cidade-UF. Bairro. Rua"
    for texto in (desc, titulo or ""):
        m = re.match(r"^[^.]{2,40}-[A-Z]{2}\.\s+([^.]{3,40})\.\s+" + TIPOS_VIA_RE, texto)
        v = _valido(m.group(1), cidade) if m else None
        if v:
            return v
    # 6) por último, nome de loteamento/condomínio/jardim citado: ainda é bem mais preciso que a cidade
    for texto in (titulo or "", desc):
        m = re.search(r"\b((?:Loteamento|Condom[ií]nio(?: Residencial)?|Residencial|Jardim|Vila|Parque)\s+[A-ZÀ-Ú][\w'À-ú]+(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ú][\w'À-ú]+){0,3})", texto)
        if m:
            n = re.sub(r"\s+", " ", m.group(1)).strip()
            if len(n) <= 40 and not re.search(r"\d", n) and len(n.split()[-1]) >= 3:
                return n
    return None


def endereco_do_texto(titulo: str | None, descricao: str | None, cidade: str | None = None) -> str | None:
    """'Rua Tucuna, 270' do texto livre. Só rua de verdade (rua, avenida...); sem rua, devolve None."""
    desc = _sem_html(descricao or "")[:2500]
    for texto in (desc, titulo or ""):
        m = re.search(
            r"(?:endere[çc]o(?: completo)?[:.\s]*|\bsitu[ao]d[ao]s?\s+(?:na|no|à|a)\s+|\bn[ao]s?\s+|\b[àa]\s+|^|[-,.]\s+)(" + TIPOS_VIA_RE + r"\s+[^,;.\-–|(]{2,50}?)(?:\s*,?\s*(?:n[ºo°.]*\s*)?(\d{1,3}(?:\.\d{3})+|\d{1,5})\b|(?=\s*[,;.\-–|(]|\s*$))",
            texto,
            flags=re.I,
        )
        if m:
            nome = m.group(1).strip()
            via, _ = via_e_numero(nome + ", 1")
            if via and not re.search(r"\b(apto|bloco|lote|quadra)\b|[\"“”'`]", nome, re.I) and re.match(r"\S+\s+[\wÀ-ú]", nome):
                num = (m.group(2) or "").replace(".", "")
                return f"{nome}, {num}" if num and num != "0" else nome
    return None


def extrair_local(titulo: str | None, descricao: str | None, endereco: str | None, bairro: str | None, cidade: str | None, uf: str | None) -> tuple[str | None, str | None]:
    """(bairro, endereço) completando só o que falta. Nunca troca um valor que a fonte já informou."""
    novo_bairro = bairro or bairro_do_texto(titulo, descricao, endereco, cidade, uf)
    novo_end = endereco
    if not endereco or len(endereco) > 100:
        achado = endereco_do_texto(titulo, f"{endereco or ''} {descricao or ''}", cidade)
        if achado:
            novo_end = achado
    return novo_bairro, novo_end


_UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR",
    "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}
# palavras que abrem o título ("Terreno Palmeira das Missões/RS") e não fazem parte do nome da cidade
_ABRE_TITULO = {
    "terreno", "casa", "apartamento", "apto", "lote", "lotes", "imovel", "sala", "loja", "galpao", "sitio", "fazenda", "chacara",
    "predio", "area", "gleba", "rua", "avenida", "av", "estrada", "rodovia", "praca", "sobrado", "conjunto", "edificio", "cobertura",
    "flat", "kitnet", "vaga", "box", "garagem", "barracao", "armazem", "salao", "comercial", "residencial", "rural", "urbano",
}
_CIDADE_UF = re.compile(
    r"([A-ZÀ-Ý][\wÀ-ÿ'’.\-]*(?:\s+(?:d[aeo]s?|e|[A-ZÀ-Ý][\wÀ-ÿ'’.\-]*)){0,4})\s*/\s*([A-Z]{2})\b(?![\w/])"
)


def cidade_uf_do_texto(titulo: str | None, descricao: str | None = None) -> tuple[str | None, str | None]:
    """Cidade e UF escritas como "Rio Branco/AC" no título (ou, se não houver, na descrição).

    Devolve (cidade, uf). Se o nome antes da barra não localiza nada ("Centro/RJ"), devolve só a UF.
    Usa o primeiro "Nome/UF" do texto que tenha UF válida."""
    for texto in (titulo, descricao):
        if not texto:
            continue
        for m in _CIDADE_UF.finditer(_sem_html(texto)):
            uf = m.group(2)
            if uf not in _UFS:
                continue
            palavras = m.group(1).split()
            while len(palavras) > 1 and sem_acento(palavras[0]).lower().strip(".") in _ABRE_TITULO:
                palavras = palavras[1:]
            nome = " ".join(palavras).strip(" -.,;:")
            baixo = sem_acento(nome).lower()
            if (len(nome) < 3 or len(nome) > 40 or re.search(r"\d", nome) or baixo in GENERICOS
                    or baixo in _ABRE_TITULO or nome.upper() == nome and len(nome) <= 3):
                return None, uf
            return nome, uf
    return None, None
