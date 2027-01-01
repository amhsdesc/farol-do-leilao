"""Transforma o texto cru das fontes em valores padronizados.

Todas as funções aceitam None e devolvem None quando não há como interpretar:
melhor um campo vazio do que um valor inventado.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from .localidade import cidade_uf_do_texto, extrair_local
from .detalhes_texto import detalhes_do_texto
from .modelos import Lote, LoteBruto

FUSO = ZoneInfo("America/Sao_Paulo")

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR",
    "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}
NOMES_UF = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA",
    "mato grosso": "MT", "mato grosso do sul": "MS", "minas gerais": "MG", "para": "PA",
    "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
    "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR",
    "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}


# ---------------------------------------------------------------- texto

def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def simplificar(texto: Any) -> str:
    """minúsculas, sem acento, espaços únicos."""
    if texto is None:
        return ""
    t = sem_acento(str(texto)).lower()
    return re.sub(r"\s+", " ", t).strip()


def limpar(texto: Any) -> str | None:
    if texto is None:
        return None
    t = re.sub(r"\s+", " ", str(texto)).strip()
    return t or None


# ---------------------------------------------------------------- números

def numero(valor: Any) -> Decimal | None:
    """Aceita 'R$ 1.234.567,89', '1234567.89', 1234.5, '45,12 m²'. Devolve Decimal."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, (int, float, Decimal)):
        try:
            return Decimal(str(valor))
        except InvalidOperation:
            return None
    t = str(valor)
    m = re.search(r"-?\d[\d.,]*", t.replace("\xa0", " "))
    if not m:
        return None
    s = m.group(0).rstrip(".,")
    negativo = s.startswith("-")
    s = s.lstrip("-")
    if "," in s and "." in s:
        # o separador que aparece por último é o decimal
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # padrão brasileiro: uma vírgula = decimal; várias = milhar
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif "." in s:
        # várias = milhar ('1.234.567'); uma seguida de 3 dígitos = milhar ('450.000'); senão decimal ('49.54')
        if s.count(".") > 1 or len(s.split(".")[-1]) == 3:
            s = s.replace(".", "")
    if negativo:
        s = "-" + s
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def dinheiro(valor: Any) -> Decimal | None:
    n = numero(valor)
    if n is None or n < 1:  # R$ 0,01 é preenchimento do site (Superbid), não preço
        return None
    return n.quantize(Decimal("0.01"))


def inteiro(valor: Any) -> int | None:
    n = numero(valor)
    return int(n) if n is not None else None


def area(valor: Any) -> Decimal | None:
    n = numero(valor)
    if n is None or n < 1:  # 0,01 m² é preenchimento da fonte, não área
        return None
    return n.quantize(Decimal("0.01"))


# ---------------------------------------------------------------- datas

_MESES = {
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}


def data_hora(valor: Any) -> datetime | None:
    """Aceita '12/10/2026 14:00', '12/10/2026 às 14h30', '2026-10-12T14:00:00', '12 de outubro de 2026'."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=FUSO)
    t = simplificar(valor)
    try:
        d = datetime.fromisoformat(str(valor).strip().replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=FUSO)
    except ValueError:
        pass
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", t)
    if m:
        dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"(\d{1,2}) de ([a-z]{3})[a-z]* de (\d{4})", t)
        if not m or m.group(2) not in _MESES:
            return None
        dia, mes, ano = int(m.group(1)), _MESES[m.group(2)], int(m.group(3))
    if ano < 100:
        ano += 2000
    hora = minuto = 0
    h = re.search(r"(\d{1,2})\s*(?:h|:)\s*(\d{2})?", t[m.end():])
    if h:
        hora, minuto = int(h.group(1)), int(h.group(2) or 0)
    try:
        return datetime(ano, mes, dia, hora, minuto, tzinfo=FUSO)
    except ValueError:
        return None


# ---------------------------------------------------------------- categorias

def booleano(valor: Any) -> bool | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        return valor
    t = simplificar(valor)
    if t in {"sim", "s", "true", "1", "yes", "aceita"} or t.startswith("sim"):
        return True
    if t in {"nao", "n", "false", "0", "no"} or t.startswith("nao"):
        return False
    return None


_TIPOS = [
    ("apartamento", ["apartamento", "apto", "flat", "cobertura", "kitnet", "kitinete", "studio", "loft"]),
    ("casa", ["casa", "sobrado", "residencia"]),
    ("rural", ["rural", "rurais", "fazenda", "sitio", "chacara", "gleba"]),
    ("terreno", ["terreno", "lote urbano", "area urbana"]),
    ("galpao", ["galpao", "galpoes", "armazem", "industrial", "industriais", "deposito"]),
    ("comercial", ["comercial", "comerciais", "sala", "loja", "predio", "edificio", "escritorio", "hotel", "posto"]),
    ("vaga", ["vaga de garagem", "vagas de garagem", "box de garagem"]),
]


def tipo(valor: Any, *textos_extra: Any) -> str:
    for texto in (valor, *textos_extra):
        t = simplificar(texto)
        if not t:
            continue
        for nome, palavras in _TIPOS:
            if any(re.search(rf"\b{p}", t) for p in palavras):
                return nome
    return "outros"


# número único do processo (CNJ): NNNNNNN-DD.AAAA.J.TR.OOOO; J = ramo da Justiça, TR = tribunal
_CNJ = re.compile(r"\b\d{7}-?\d{2}\.?\d{4}\.?([1-9])\.?(\d{2})\.?\d{4}\b")


def modalidade(valor: Any, *textos_extra: Any) -> str:
    for texto in (valor, *textos_extra):
        t = simplificar(texto)
        if not t:
            continue
        if "venda direta" in t or "venda online" in t or "compra direta" in t:
            return "venda_direta"
        if "licitacao" in t:
            return "licitacao"
        if "judicial" in t and "extra" not in t:
            return "judicial"
        if "extrajudicial" in t or "extra judicial" in t or "sfi" in t or "9.514" in t or "alienacao fiduciaria" in t:
            return "extrajudicial"
        if "hasta" in t or "processo" in t or "vara" in t or _CNJ.search(str(texto)):  # número CNJ = há processo judicial
            return "judicial"
    return "outros"


def status(valor: Any) -> str:
    t = simplificar(valor)
    if not t:
        return "ativo"
    if "suspens" in t:
        return "suspenso"
    if "arrematad" in t or "vendid" in t:
        return "arrematado"
    if "desert" in t:
        return "deserto"
    if "encerrad" in t or "finalizad" in t or "cancelad" in t or "retirad" in t:
        return "encerrado"
    return "ativo"


def ocupacao(valor: Any, *textos_extra: Any) -> str:
    """Só afirma o que a fonte afirma. Sem menção = nao_informado."""
    for texto in (valor, *textos_extra):
        t = simplificar(texto)
        if not t:
            continue
        if re.search(r"\bdesocupad|\blivre de ocupa|\bimovel vago\b|\bvazio\b", t):
            return "desocupado"
        if re.search(r"\bocupad", t):
            return "ocupado"
    return "nao_informado"


_DIVIDAS = r"(?:debitos?|dividas?|iptu|condominio|taxas? condominia|tributos?|encargos?)"
_VENDEDOR = r"(?:vendedor|comitente|credor(?: fiduciario)?|banco|caixa|alienante|proprietario|exequente)"
_COMPRADOR = r"(?:arrematante|comprador|adquirente|licitante vencedor)"


def debitos_por_conta(valor: Any, *textos_extra: Any) -> str:
    """Quem paga IPTU/condomínio atrasados. Só afirma o que a fonte afirma.

    Se qualquer trecho põe alguma dívida com o arrematante, devolve 'arrematante' (o mais cauteloso),
    mesmo que outro trecho ponha outra dívida com o vendedor.
    """
    direto = simplificar(valor)
    if direto in {"vendedor", "comitente"}:
        return "vendedor"
    if direto in {"arrematante", "comprador"}:
        return "arrematante"
    achou_vendedor = False
    for texto in (valor, *textos_extra):
        t = simplificar(texto)
        if not t:
            continue
        perto = r"[^.;]{0,120}?"
        dono = r"(?:por conta|a cargo|de responsabilidade|sob responsabilidade|responsabilidade|pagos?|quitad[oa]s?|arcad[oa]s?) (?:do|da|pelo|pela)"
        if re.search(rf"{_DIVIDAS}{perto}{dono} {_COMPRADOR}", t) or re.search(rf"{_COMPRADOR}{perto}(?:arcara|pagara|assume|assumira|responde){perto}{_DIVIDAS}", t):
            return "arrematante"
        if (
            re.search(rf"{_DIVIDAS}{perto}{dono} {_VENDEDOR}", t)
            or re.search(rf"{_VENDEDOR}{perto}(?:arcara|pagara|quitara|assume|assumira){perto}{_DIVIDAS}", t)
            or re.search(r"livre e desembaracad[oa] de (?:quaisquer )?(?:onus|debitos|dividas)", t)
            or re.search(r"sub-?rogam?(?:-se)? no (?:respectivo )?preco", t)  # CTN art. 130: saem do valor do lance
        ):
            achou_vendedor = True
    return "vendedor" if achou_vendedor else "nao_informado"


def aceita_parcelamento(valor: Any, *textos_extra: Any) -> bool | None:
    """True/False só quando a fonte diz; None quando não fala nada."""
    b = booleano(valor)
    if b is not None:
        return b
    for texto in textos_extra:
        t = simplificar(texto)
        if not t:
            continue
        if re.search(r"nao (?:aceita|admite|sera aceito|sera admitido|ha possibilidade de) (?:o )?(?:pagamento )?parcela|somente a vista|apenas a vista|exclusivamente a vista", t):
            return False
        if re.search(r"(?:aceita|admite|permite|possibilidade de)[^.;]{0,40}parcela|pagamento parcelado|proposta(?:s)? de parcelamento|em ate \d+ (?:parcelas|vezes|prestacoes)|art(?:igo)?\.? 895", t):
            return True
    return None


def uf(valor: Any) -> str | None:
    if valor is None:
        return None
    t = str(valor).strip().upper()
    if t in UFS:
        return t
    s = simplificar(valor)
    if s in NOMES_UF:
        return NOMES_UF[s]
    m = re.search(r"(?:[-/,]\s*|\b)([A-Z]{2})\s*$", str(valor).strip())
    if m and m.group(1) in UFS:
        return m.group(1)
    return None


# ---------------------------------------------------------------- comitente (quem vende)

# nome padronizado → padrões de reconhecimento (texto simplificado, sem acento)
COMITENTES: dict[str, list[str]] = {
    "Caixa Econômica Federal": [r"\bcaixa economica\b", r"\bcef\b", r"\bimovel caixa\b", r"\bcaixa\b(?! (?:postal|d.?agua|de agua|de gordura|de inspecao))"],
    "Banco do Brasil": [r"\bbanco do brasil\b", r"\bbb s\.?a\b"],
    "Santander": [r"\bsantander\b"],
    "Bradesco": [r"\bbradesco\b"],
    "Itaú Unibanco": [r"\bitau\b"],
    "BRB": [r"\bbrb\b", r"\bbanco de brasilia\b"],
    "Banrisul": [r"\bbanrisul\b"],
    "Banestes": [r"\bbanestes\b"],
    "Banpará": [r"\bbanpara\b"],
    "Emgea": [r"\bemgea\b"],
    "Sicoob": [r"\bsicoob\b"],
    "Sicredi": [r"\bsicredi\b"],
    "Cresol": [r"\bcresol\b"],
    "Banco Inter": [r"\bbanco inter\b"],
    "BTG Pactual": [r"\bbtg\b"],
    "Banco BV": [r"\bbanco bv\b", r"\bbv financeira\b", r"\bbanco votorantim\b"],
    "Safra": [r"\bsafra\b"],
    "Porto Seguro": [r"\bporto seguro\b", r"\bporto bank\b"],
    "Banco do Nordeste": [r"\bbanco do nordeste\b", r"\bbnb\b"],
    "Banco da Amazônia": [r"\bbanco da amazonia\b", r"\bbasa\b"],
    "BNDES": [r"\bbndes\b"],
    "União (SPU)": [r"\bsecretaria do patrimonio da uniao\b", r"\bspu\b", r"\bimoveis da uniao\b"],
    "Embracon": [r"\bembracon\b"],
    "Rodobens": [r"\brodobens\b"],
    "Banco Pan": [r"\bbanco pan\b"],
    "Daycoval": [r"\bdaycoval\b"],
    "Mercantil do Brasil": [r"\bmercantil do brasil\b"],
    "C6 Bank": [r"\bc6 bank\b"],
}

# Só vale no campo "comitente" informado pela fonte (na descrição, "Receita Federal" aparece por outros motivos, como débitos).
_RECEITA = re.compile(r"\bleilao federal\b|\breceita federal\b|\bsecretaria (?:especial )?da receita\b|\bdelegacia da receita\b")

# Nunca deixa o lote sem comitente: ele precisa aparecer no filtro do site.
SEM_COMITENTE_JUDICIAL = "Leilão judicial"  # valor antigo, só para limpar o que já foi gravado
SEM_COMITENTE = "Não informado"
LEILOEIRO_INDEPENDENTE = "Leiloeiro independente"  # onde a fonte é um leiloeiro individual e o lote não diz quem vende


def mesmo_nome(a: Any, b: Any) -> bool:
    """Mesmo nome escrito de jeitos diferentes ("Gabriel Silva Da Rosa" × "Gabriel Silva da Rosa"; com ou sem acento)."""
    sa = simplificar(a)
    return bool(sa) and sa == simplificar(b)


def comitente_padrao(modalidade_lote: str | None) -> str:
    return SEM_COMITENTE_JUDICIAL if modalidade_lote == "judicial" else SEM_COMITENTE


# "Comitente: X", "Vendedor: X", "Credor fiduciário: X" no texto; só vale se X parecer empresa/entidade (nunca pessoa física)
_ROTULO_VENDEDOR = re.compile(r"(?:comitente|vendedor|credor(?: fiduciario)?|cedente)\s*[:\-]\s*([^.;|\n]{4,90})", re.IGNORECASE)
_ENTIDADE = re.compile(
    r"\b(?:banco|cooperativa|s\.?a\.?|ltda|financeira|fundo|fidc|securitizadora|associacao|prefeitura|municipio|estado d[eo]|uniao|"
    r"instituto|companhia|cia|empresa|massa falida|consorcio|seguradora|condominio|caixa|crédito|credito)\b"
)


def _vendedor_no_texto(*textos: Any) -> str | None:
    for texto in textos:
        for m in _ROTULO_VENDEDOR.finditer(str(texto or "")):
            cand = re.split(r"\s(?:-|–|cnpj|cpf|inscrit)", m.group(1), flags=re.IGNORECASE)[0].strip(" ,")
            t = simplificar(cand)
            if not t or _PARECE_TITULO.search(t) or not _ENTIDADE.search(t):
                continue
            nome = comitente(cand)
            if nome and nome not in (SEM_COMITENTE, SEM_COMITENTE_JUDICIAL):
                return nome
    return None


def comitente_final(informado: Any, textos: tuple, fonte_nome: str | None = None) -> str:
    """Nunca devolve vazio. Ordem: o comitente informado/reconhecido; o vendedor (entidade) citado no texto; e, se a fonte
    não diz quem vende, o nome de onde o leilão acontece (a casa de leilões ou o leiloeiro), como é com a Lance.
    Não deduzimos tribunal pela UF nem pelo processo: evita dezenas de "tribunais" no filtro."""
    return comitente(informado, *textos) or _vendedor_no_texto(*textos) or limpar(fonte_nome) or SEM_COMITENTE


# Nome de leilão/lote que algumas fontes gravam no lugar do comitente ("LEILÃO FEDERAL - SÃO PAULO", "VENDA DIRETA CIVIA - ...").
_ENTIDADE_NO_TITULO = re.compile(r"^leilao de imoveis d[aeo]s? (.{3,80})$")
_PARECE_TITULO = re.compile(
    r"^(?:leilao|leiloes|venda|compre|oportunidade|edital|\d+\s*(?:o|a)?\s*(?:leilao|vara|hasta|praca))\b"
    r"|^(?:imoveis|imovel|terrenos?|casas?|apartamentos?|lotes?)\s+(?:de|em|no|na|nos|nas|com|para|a venda)\b"
    r"|\b20\d\d\b|\bsold\b|/\s*[a-z]{2}$"
)


# Descrição de imóvel/anúncio gravada como se fosse o vendedor ("Fração de Terras Rurais com Superfície de 53.765m²",
# "Ótimo Terreno Urbano Sem Benfeitorias Na Cidade de Pelotas/r..."). Vendedor de verdade é nome curto de pessoa ou empresa.
_PARECE_DESCRICAO = re.compile(
    r"\b(?:terrenos?|fracao|fracoes|gleba|benfeitorias?|superficie|apartamentos?|matriculas?|imovel|imoveis|"
    r"otimo|excelente|oportunidade|lote|lotes|casa de|sala comercial)\b"
    r"|\d\s*(?:m2|m²|ha|hectares?|metros)\b|\bna cidade de\b|\bsem benfeitorias\b"
    r"|\b(?:rua|avenida|travessa|rodovia)\s"
    # começo típico de anúncio: "Casa - Rua…", "Apto 201…", "Box de Garagem", "Complexo Industrial…", "Direitos e Ações…"
    r"|^(?:casa|apto?|apart|apt|box|cobertura|complexo|edificio|predio|direitos|unidades?|galpao|galpoes|sala|salas|loja|lojas|"
    r"sitio|chacara|area|vaga|vagas|duplex|triplex|kitnet|studio|garagem|terras?|conjunto de)\b"
    r"|^\d[\d.,]*\s"  # começa por número: "12 Apartamentos…", "39.729.100 Fulano…", "110.000.00m2 - …"
)


def _parece_descricao(texto: Any) -> bool:
    bruto = str(texto or "")
    t = simplificar(bruto)
    return len(t) > 70 or "..." in bruto or "…" in bruto or bool(_PARECE_DESCRICAO.search(t))


def _comitente_do_titulo(texto: Any) -> tuple[bool, str | None]:
    """(parece título de leilão?, entidade citada no título). "LEILÃO DE IMÓVEIS DA CELESC S.A." → (True, "CELESC S.A.")."""
    t = simplificar(texto)
    m = _ENTIDADE_NO_TITULO.match(t)
    if m:
        original = re.sub(r"^\s*leil[ãa]o de im[óo]veis d[aeo]s?\s+", "", str(texto), flags=re.IGNORECASE)
        return True, limpar(original)
    return bool(_PARECE_TITULO.search(t)), None


# nome simplificado → (nome, preposição): "Tribunal de Justiça do Paraná", "…de São Paulo", "…da Bahia"
_ESTADOS = {
    "acre": ("Acre", "do"), "alagoas": ("Alagoas", "de"), "amapa": ("Amapá", "do"), "amazonas": ("Amazonas", "do"),
    "bahia": ("Bahia", "da"), "ceara": ("Ceará", "do"), "distrito federal": ("Distrito Federal", "do"),
    "espirito santo": ("Espírito Santo", "do"), "goias": ("Goiás", "de"), "maranhao": ("Maranhão", "do"),
    "mato grosso": ("Mato Grosso", "de"), "mato grosso do sul": ("Mato Grosso do Sul", "de"),
    "minas gerais": ("Minas Gerais", "de"), "para": ("Pará", "do"), "paraiba": ("Paraíba", "da"), "parana": ("Paraná", "do"),
    "pernambuco": ("Pernambuco", "de"), "piaui": ("Piauí", "do"), "rio de janeiro": ("Rio de Janeiro", "do"),
    "rio grande do norte": ("Rio Grande do Norte", "do"), "rio grande do sul": ("Rio Grande do Sul", "do"),
    "rondonia": ("Rondônia", "de"), "roraima": ("Roraima", "de"), "santa catarina": ("Santa Catarina", "de"),
    "sao paulo": ("São Paulo", "de"), "sergipe": ("Sergipe", "de"), "tocantins": ("Tocantins", "do"),
}
def _nome_tj(estado: str) -> str:
    nome, prep = _ESTADOS[estado]
    return f"Tribunal de Justiça {prep} {nome}"


_TRIBUNAL = re.compile(r"^(?:tribunal de justica|tj)\s*(?:do estado |de |do |da |-\s*)*([a-z ]+?)\s*(?:\(.*\))?$")
_MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "em", "com"}


_UF_ESTADO = {
    "ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia", "ce": "ceara", "df": "distrito federal",
    "es": "espirito santo", "go": "goias", "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul",
    "mg": "minas gerais", "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
    "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul", "ro": "rondonia", "rr": "roraima",
    "sc": "santa catarina", "sp": "sao paulo", "se": "sergipe", "to": "tocantins",
}
_COMARCA = re.compile(r"^comarca d[eao]s? .+?[-/ ]\s*([a-z]{2})\s*(?:\(.*\))?$")


def _comarca(t: str) -> str | None:
    """"Comarca de Tijucas-SC (eletrônico)" → o tribunal do estado: a comarca é só o foro, quem vende é a Justiça."""
    m = _COMARCA.match(t)
    estado = _UF_ESTADO.get(m.group(1)) if m else None
    return _nome_tj(estado) if estado else None


def _tribunal(t: str) -> str | None:
    """Mesmo tribunal escrito de jeitos diferentes ("TRIBUNAL DE JUSTICA DO PARANA", "Tribunal de Justiça do Estado de São Paulo")."""
    sigla = re.fullmatch(r"tj\s*-?\s*([a-z]{2})", t)
    if sigla and sigla.group(1) in _UF_ESTADO:
        return _nome_tj(_UF_ESTADO[sigla.group(1)])
    t = re.sub(r"\s*[-(]?\s*\btj[a-z]{2}\b\)?$", "", t)  # "… de São Paulo TJSP"
    m = _TRIBUNAL.match(t)
    if m and m.group(1).strip() in _ESTADOS:
        return _nome_tj(m.group(1).strip())
    m = re.fullmatch(r"([a-z ]+?)\s+tribunal de justica(?:\s+do estado)?", t)  # estado antes: "Sao Paulo Tribunal de Justica"
    if m and m.group(1).strip() in _ESTADOS:
        return _nome_tj(m.group(1).strip())
    return None


def _capitalizar(texto: str) -> str:
    """Nome todo em maiúsculas (ou minúsculas) vira "Nome Próprio"; sigla (S.A., LTDA, BRB) e misto ficam como vieram."""
    if texto != texto.upper() and texto != texto.lower():  # misto: só ajusta as preposições ("Com" → "com")
        return " ".join(w.lower() if i > 0 and w.lower() in _MINUSCULAS else w for i, w in enumerate(texto.split(" ")))
    palavras = []
    for i, w in enumerate(texto.lower().split(" ")):
        if re.fullmatch(r"(?:[a-z]\.){2,}|s/?a|ltda|me|epp|eireli|cef|bb|brb|bndes|spu|fgts|inss", w):
            palavras.append(w.upper())
        elif w in _MINUSCULAS and i > 0:
            palavras.append(w)
        else:
            palavras.append(w[:1].upper() + w[1:])
    return " ".join(palavras)


def comitente(valor: Any, *textos_extra: Any) -> str | None:
    """Padroniza quem vende. Primeiro o campo informado, depois título/descrição.

    Comitente informado que é só o nome do leilão ("LEILÃO FEDERAL - SÃO PAULO") não serve como vendedor: é ignorado
    (a entidade citada no título, como "CELESC S.A.", é aproveitada)."""
    for texto in (valor, *textos_extra):
        t = simplificar(texto)
        if not t or (texto is valor and len(re.findall(r"[a-z]", t)) < 2):  # "." ou "-" não é vendedor
            continue
        for nome, padroes in COMITENTES.items():
            if any(re.search(p, t) for p in padroes):
                return nome
        if texto is valor and _RECEITA.search(t):
            return "Receita Federal"
        if texto is valor and (trib := _tribunal(t) or _comarca(t)):
            return trib
        if texto is valor:  # comitente informado e não reconhecido: mantém como veio, salvo se for título de leilão
            titulo, entidade = _comitente_do_titulo(valor)
            if entidade:
                return entidade
            if not titulo and not _parece_descricao(valor):
                return _capitalizar(limpar(valor))
    return None


# ---------------------------------------------------------------- endereço

_ABREVIACOES = {
    r"\br\b": "rua", r"\bav\b": "avenida", r"\bavda\b": "avenida", r"\btv\b": "travessa",
    r"\bal\b": "alameda", r"\bpca\b": "praca", r"\brod\b": "rodovia", r"\best\b": "estrada",
    r"\bqd\b": "quadra", r"\bq\b": "quadra", r"\bqda\b": "quadra", r"\bconj\b": "conjunto",
    r"\bcj\b": "conjunto", r"\bbl\b": "bloco", r"\blt\b": "lote", r"\bapto?\b": "apartamento",
    r"\bap\b": "apartamento", r"\bn[o°º]?\b": "", r"\bnumero\b": "", r"\bs/?n\b": "sn",
    r"\bcs\b": "casa", r"\bed\b": "edificio", r"\bedif\b": "edificio",
}


def endereco_normalizado(endereco: Any) -> str | None:
    t = simplificar(endereco)
    if not t:
        return None
    t = re.sub(r"cep:?\s*\d{5}-?\d{3}", " ", t)
    t = re.sub(r"[^\w\s]", " ", t)
    for padrao, subst in _ABREVIACOES.items():
        t = re.sub(padrao, subst, t)
    return re.sub(r"\s+", " ", t).strip() or None


# ---------------------------------------------------------------- descrição

def extrair_da_descricao(texto: str | None) -> dict[str, Any]:
    """Tira áreas, quartos e vagas de descrições livres (padrão Caixa e similares)."""
    if not texto:
        return {}
    t = simplificar(texto)
    out: dict[str, Any] = {}
    padroes = {
        "area_privativa": r"([\d.,]+)\s*(?:m2|m²)?\s*de area privativa|area privativa:?\s*([\d.,]+)",
        "area_total": r"([\d.,]+)\s*(?:m2|m²)?\s*de area total|area total:?\s*([\d.,]+)",
        "area_terreno": r"([\d.,]+)\s*(?:m2|m²)?\s*de area do terreno|area do terreno:?\s*([\d.,]+)",
        "quartos": r"(\d+)\s*(?:qto\(s\)|quartos?|dormitorios?|dorms?)",
        "vagas": r"(\d+)\s*vagas?",
    }
    for campo, padrao in padroes.items():
        m = re.search(padrao, t)
        if m:
            bruto = next(g for g in m.groups() if g)
            valor = inteiro(bruto) if campo in {"quartos", "vagas"} else area(bruto)
            if valor:
                out[campo] = valor
    return out


# ---------------------------------------------------------------- avaliação x dívida

_VALOR = r"r\$\s*(\d[\d.]*(?:,\d{2})?)"
_ROTULO_AVALIACAO = re.compile(r"(?:avaliacao(?: atualizada| do imovel| total)?|avaliado em)\s*[:\-]?\s*(?:de |em )?" + _VALOR)
_ROTULO_DIVIDA = re.compile(r"(?:divida|debito|saldo devedor|valor da causa|valor da execucao)[^.;$]{0,80}?" + _VALOR)


def avaliacao_conferida(valor: Decimal | None, *textos: Any) -> Decimal | None:
    """Corrige a dívida lida como avaliação. Só age quando o próprio texto chama o valor extraído de dívida."""
    if valor is None:
        return None
    t = simplificar(" ".join(str(x) for x in textos if x))
    dividas = {dinheiro(m) for m in _ROTULO_DIVIDA.findall(t)}
    avaliacoes = [dinheiro(m) for m in _ROTULO_AVALIACAO.findall(t)]
    if valor not in dividas or valor in avaliacoes:
        return valor
    return avaliacoes[-1] if avaliacoes else None


def nome_lugar(texto: Any) -> str | None:
    """Cidade e bairro: "Rio De Janeiro" → "Rio de Janeiro"; tudo em maiúsculas vira nome próprio."""
    t = limpar(texto)
    if not t:
        return None
    if t == t.upper() or t == t.lower():
        t = " ".join(w[:1].upper() + w[1:] for w in t.lower().split(" "))
    return " ".join(w.lower() if i and w.lower() in _MINUSCULAS else w for i, w in enumerate(t.split(" ")))


# ---------------------------------------------------------------- sanidade

_CIDADE_LIXO = re.compile(r"\d|matr[ií]cula|\bvara\b|registro|\btrt\d?\b|\bkm\b|medi[cç][oõ]es|conforme|objeto|\||\b[aá]rea\b|m²", re.I)
_LOTE_DE_TESTE = re.compile(r"\b(para|de)\s+teste\b|\bteste\s+(de|do)\s+(sistema|cadastro)\b", re.I)


def cidade_plausivel(nome: str | None) -> str | None:
    """Nome de cidade de verdade: descarta o que a fonte (ou a leitura por IA) pôs no lugar, como trecho de matrícula ou vara."""
    if not nome or len(nome) < 3 or len(nome) > 45 or _CIDADE_LIXO.search(nome):
        return None
    return nome


def data_plausivel(d: datetime | None, agora: datetime) -> datetime | None:
    """Descarta data de leilão fora de época (lote de teste em 2040, ano digitado errado)."""
    return d if d and 2015 <= d.year <= agora.year + 3 else None


def lote_de_teste(titulo: Any) -> bool:
    return bool(_LOTE_DE_TESTE.search(str(titulo or "")))


# ---------------------------------------------------------------- lote

def _comitente_do_lote(informado: Any, textos: tuple, padroes: dict[str, Any]) -> str:
    """Quem vende. Em fonte de leiloeiro individual, o próprio leiloeiro nunca é o vendedor: se o comitente que sobrou é o
    nome dele (em qualquer grafia), o lote entra no grupo "Leiloeiro independente" do filtro, e não numa linha só dele."""
    sem = padroes.get("sem_comitente")
    nome = comitente_final(informado, textos, sem or padroes.get("leiloeiro") or padroes.get("nome"))
    if sem == LEILOEIRO_INDEPENDENTE and mesmo_nome(nome, padroes.get("leiloeiro") or padroes.get("nome")):
        return LEILOEIRO_INDEPENDENTE
    return nome


# Regra do projeto: o DF é um município só (Brasília) e a região administrativa é o bairro. Entram aqui só as regiões
# confirmadas pelo dono do produto; as outras (Taguatinga, Samambaia...) seguem como a fonte escreve, até ele decidir.
REGIOES_DO_DF_COMO_BAIRRO = {"aguas claras": "Águas Claras"}


def cidade_e_bairro_do_df(cidade: str | None, bairro: str | None, uf_lote: str | None) -> tuple[str | None, str | None]:
    regiao = REGIOES_DO_DF_COMO_BAIRRO.get(simplificar(cidade or "").lower()) if uf_lote == "DF" else None
    return ("Brasília", regiao) if regiao else (cidade, bairro)


def normalizar(bruto: LoteBruto, padroes: dict[str, Any] | None = None, agora: datetime | None = None) -> Lote:
    """Converte LoteBruto em Lote. `padroes` preenche campos que a fonte não informa (ex.: uf)."""
    padroes = padroes or {}
    agora = agora or datetime.now(FUSO)
    textos = (bruto.titulo, bruto.descricao)
    extra = extrair_da_descricao(" ".join(filter(None, textos)))
    do_texto = detalhes_do_texto(*textos) if padroes.get("detalhes_do_texto") else {}
    # a leitura rigorosa vale mais; onde ela não afirma nada, fica o que já era lido antes
    extra.update({k: v for k, v in do_texto.items() if k.startswith("area_")})

    def campo(nome: str) -> Any:
        v = getattr(bruto, nome)
        return v if v not in (None, "", []) else padroes.get(nome)

    d1, d2 = data_plausivel(data_hora(campo("data_praca1")), agora), data_plausivel(data_hora(campo("data_praca2")), agora)
    if d1 and d2 and d2 < d1:  # a 2ª praça nunca vem antes da 1ª: uma das datas veio errada, fica a 1ª
        d2 = None
    v1, v2 = dinheiro(campo("valor_praca1")), dinheiro(campo("valor_praca2"))
    lance = dinheiro(campo("lance_minimo"))
    praca = inteiro(campo("praca_atual"))

    # praça vigente pelas datas, quando a fonte não diz
    if praca is None and (d1 or d2):
        if d1 and d1 >= agora:
            praca = 1
        elif d2:
            praca = 2
    if lance is None:
        lance = v2 if praca == 2 and v2 else v1 or v2

    lat, lon = bruto.lat, bruto.lon
    if lat is not None and lon is not None:
        try:
            lat, lon = float(lat), float(lon)
            if not (-35 < lat < 6 and -75 < lon < -30):  # fora do Brasil
                lat = lon = None
        except (TypeError, ValueError):
            lat = lon = None

    cidade_lote, uf_lote = cidade_plausivel(nome_lugar(campo("cidade"))), uf(campo("uf"))
    if not cidade_lote:
        # a fonte não separou a cidade, mas o título diz "Cidade/UF": vale o que o título diz (inclusive a UF,
        # que nas fontes lidas por IA às vezes vem do padrão da fonte e erra: lote de RS marcado como RJ)
        cidade_texto, uf_texto = cidade_uf_do_texto(limpar(bruto.titulo), limpar(bruto.descricao))
        if cidade_texto:
            cidade_lote, uf_lote = nome_lugar(cidade_texto), uf_texto
        elif uf_texto and not uf_lote:
            uf_lote = uf_texto
    # bairro e rua que a fonte não separa em campo próprio, mas escreve no título, no endereço ou na descrição
    bairro_lote, endereco = extrair_local(
        limpar(bruto.titulo), limpar(bruto.descricao), limpar(campo("endereco")), nome_lugar(campo("bairro")), cidade_lote, uf_lote
    )
    bairro_lote = nome_lugar(bairro_lote)
    cidade_lote, bairro_lote = cidade_e_bairro_do_df(cidade_lote, bairro_lote, uf_lote)
    avaliacao = avaliacao_conferida(dinheiro(campo("valor_avaliacao")), *textos)
    v_texto = do_texto.get("valor_avaliacao")
    # avaliação lida do texto só vale se for compatível com o lance (de 0,3x a 20x)
    if avaliacao is None and v_texto and (not lance or lance * Decimal("0.3") <= v_texto <= lance * 20):
        avaliacao = v_texto
    a_priv = area(campo("area_privativa")) or extra.get("area_privativa")
    a_total = area(campo("area_total")) or extra.get("area_total")
    if a_priv and a_total and a_total < a_priv / 10:  # 0,64 m² de "total" para 108 m² privativos: leitura errada
        a_total = None
    return Lote(
        id_externo=str(bruto.id_externo).strip(),
        url=limpar(bruto.url),
        titulo=limpar(bruto.titulo),
        descricao=limpar(bruto.descricao),
        tipo=tipo(campo("tipo"), *textos),
        modalidade=modalidade(campo("modalidade"), *textos),
        status=status(campo("status")),
        uf=uf_lote,
        cidade=cidade_lote,
        bairro=bairro_lote,
        endereco=endereco,
        endereco_normalizado=endereco_normalizado(endereco),
        lat=lat,
        lon=lon,
        area_privativa=a_priv,
        area_total=a_total,
        area_terreno=area(campo("area_terreno")) or extra.get("area_terreno"),
        quartos=inteiro(campo("quartos")) or extra.get("quartos"),
        vagas=inteiro(campo("vagas")) or extra.get("vagas"),
        matricula=limpar(campo("matricula")) or do_texto.get("matricula"),
        cartorio=limpar(campo("cartorio")),
        valor_avaliacao=avaliacao,
        lance_minimo=lance,
        praca_atual=praca,
        data_praca1=d1,
        valor_praca1=v1,
        data_praca2=d2,
        valor_praca2=v2,
        ocupacao=ocupacao(campo("ocupacao"), *textos),
        aceita_financiamento=booleano(campo("aceita_financiamento")),
        aceita_fgts=booleano(campo("aceita_fgts")),
        aceita_parcelamento=aceita_parcelamento(campo("aceita_parcelamento"), *textos),
        debitos_por_conta=debitos_por_conta(campo("debitos_por_conta"), *textos),
        leiloeiro=limpar(campo("leiloeiro")),
        comitente=_comitente_do_lote(campo("comitente"), textos, padroes),
        processo=limpar(campo("processo")),
        edital_url=limpar(campo("edital_url")),
        fotos=[f for f in (bruto.fotos or []) if f][:30],
        dados=bruto.dados or {},
    )
