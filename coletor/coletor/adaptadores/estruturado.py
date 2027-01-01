"""Leitura sem IA de páginas de lote que trazem os dados prontos em JSON dentro do HTML.

A família de sites "Leilão PRO / suporteleiloes" (leilaobrasil, peterlongo, trileiloes, luizlobato...)
entrega cada página de lote já com `var lote = {...}` embutido. Lemos esse JSON em vez de pagar a IA.

`ler()` devolve:
  - dict de campos  → lote de imóvel lido com segurança (monte com Adaptador.montar);
  - NAO_IMOVEL      → a página é de outra coisa (veículo, máquina...): pule, sem IA;
  - None            → não deu para ter certeza (sem JSON, sem cidade/UF, status estranho): siga o caminho normal.
Na dúvida devolve None: errar para o lado da IA custa centavos; errar para o outro lado publica dado ruim.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..normalizar import simplificar, tipo as normalizar_tipo, uf as normalizar_uf

NAO_IMOVEL = object()

_NAO_IMOVEL = re.compile(r"\b(veiculo|carro|moto|caminhao|onibus|automovel|maquina|sucata|equipamento|movel|moveis|semovente|joia|eletronic|areia|brita|cascalho|entulho|gasolina|etanol|diesel|combustivel|compressor|litros|fiat|chevrolet|volkswagen|renault|toyota|hyundai|yamaha|vw|kombi|saveiro|pick|caminhonete|camioneta|astra|ford|honda|zafira|cadeira|cadeiras|ventilador|ventiladores|aspirador|aspiradores|aparelho|aparelhos|telhas|prensa|retalhos|geladeira|geladeiras|tecidos|kgs|toneladas|lancha|lanchas|embarcacao|embarcacoes|barco|jetski|forno|fornos|trator|tratores|colheitadeira|reboque|carreta|notebook|televisao|celular|empilhadeira|empilhadeiras|peugeot|citroen|nissan|jeep|scania|iveco|volvo|mitsubishi|suzuki|kawasaki|bmw|audi|harley)")
_IMOVEL = re.compile(r"\b(imov|imoveis|terreno|apart|apto|casa|residen|suite|terras|chale|area|box |garagem|vaga|comercial|rural|galpao|sala|loja|conjunto|fazenda|chacara|sitio|lote|gleba|cobertura|edificio|predio|hotel|barrac)")
_CIDADE_UF = re.compile(r"(?:^|[-–,]\s*)([A-ZÀ-Ú][\wÀ-ú'. ]{1,40}?)\s*[-/]\s*([A-Z]{2})\s*$")
_CIDADE_UF_INICIO = re.compile(r"^([A-ZÀ-Ú][A-ZÀ-Ú'. ]{1,40}?)\s*/\s*([A-Z]{2})\s*[-–:]")  # "RIO VERDE/GO - UMA CASA ..."


# Página de evento (lista de lotes): /eventos/leilao/<id>/<slug>, sem o trecho /lote.
# o trecho final nunca começa com "lote": em /leilao/743/lote-001-um-terreno... o lote é a página, não o evento
_EVENTO = re.compile(r"/(?:eventos/)?leilao/\d+(?:/(?!lote)[^/?#]+)?/?(?:[?#].*)?$")


# Páginas de navegação que nunca são um lote (lista de lotes, planilha, sala online, login...).
_NAVEGACAO = re.compile(r"/(?:evento/(?:detalhes|redirect[^/]*)/[^/?#]+|lotes/lista|planilha|online|auditorio[^/?#]*|arrematante/[^/?#]+|login|cadastro)/?(?:[?#].*)?$", re.I)


# /categoria/6/imoveis/leilao/804/01-um-imovel-...: dentro de uma categoria, o trecho depois do número do leilão é o lote
_LOTE_EM_CATEGORIA = re.compile(r"/categoria/\d+/[^/?#]+/leilao/\d+/[^/?#]+")


def pagina_de_evento(url: str) -> bool:
    if _LOTE_EM_CATEGORIA.search(url or ""):
        return False
    return bool(_EVENTO.search(url)) or pagina_de_lista(url) or bool(_NAVEGACAO.search(url or ""))


def extrair_var_lote(html: str) -> dict | None:
    """Acha `var lote = {...}` e devolve o dict (varredura por chaves balanceadas, respeitando strings)."""
    i = html.find("var lote =")
    if i < 0:
        return None
    j = html.find("{", i)
    if j < 0:
        return None
    prof, dentro, esc = 0, False, False
    for k in range(j, len(html)):
        c = html[k]
        if dentro:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                dentro = False
        elif c == '"':
            dentro = True
        elif c == "{":
            prof += 1
        elif c == "}":
            prof -= 1
            if prof == 0:
                try:
                    obj = json.loads(html[j : k + 1])
                except ValueError:
                    return None
                return obj if isinstance(obj, dict) else None
    return None


def _txt(html_ou_texto: Any) -> str:
    if not html_ou_texto:
        return ""
    return re.sub(r"\s+", " ", BeautifulSoup(str(html_ou_texto), "lxml").get_text(" ", strip=True)).strip()


def _data(d: Any) -> str | None:
    """{'date': '2026-11-03 10:02:00.000000', ...} → '2026-11-03T10:02'."""
    s = d.get("date") if isinstance(d, dict) else d
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", str(s or ""))
    return f"{m.group(1)}T{m.group(2)}" if m else None


def _valor(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def _caixa_cidade(nome: str) -> str:
    """'SANTA HELENA DE GOIÁS' → 'Santa Helena de Goiás' (só mexe em nome todo em maiúsculas)."""
    if not nome.isupper():
        return nome
    return " ".join(p.lower() if p.lower() in {"de", "da", "do", "das", "dos", "e"} and i else p.capitalize() for i, p in enumerate(nome.lower().split()))


def _local(bem: dict, titulo: str, texto: str) -> tuple[str | None, str | None, str | None]:
    """cidade, uf, bairro: do JSON; se faltar, de 'Cidade - UF' no título ou numa linha do texto."""
    cidade, uf, bairro = (bem.get("cidade") or None), normalizar_uf(bem.get("uf")), (bem.get("bairro") or None)
    if cidade and uf:
        return cidade.strip(), uf, bairro
    candidatos = [titulo] + [l.strip() for l in texto.splitlines()[:60]]
    for c in candidatos:
        m = (_CIDADE_UF.search(c) or _CIDADE_UF_INICIO.search(c.strip())) if c and len(c) < 300 else None
        if m and normalizar_uf(m.group(2)):
            return _caixa_cidade(m.group(1).strip()), normalizar_uf(m.group(2)), bairro
    return None, None, None


_CATEGORIA_URL = re.compile(r"/oferta/(?:leilao|venda-direta)/([^/?#]+)(?:/([^/?#]+))?/\d+/")
_LISTA = re.compile(r"/leiloes/\d+(?:[?#/]|$)")
_DATA_TXT = r"(\d{1,2}/\d{1,2}/\d{4})(?:[^\n]*?(\d{1,2}:\d{2}))?"
_LEILAO_TXT = re.compile(
    r"([12])\s*[ºo°]\s*leil[ãa]o\s*(?:Abertura:?\s*" + _DATA_TXT + r"[^\n]*\n\s*)?(?:Encerramento:?\s*" + _DATA_TXT + r")?", re.I)


def _categoria_da_url(url: str) -> tuple[str | None, str | None]:
    m = _CATEGORIA_URL.search(url or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def pagina_de_lista(url: str) -> bool:
    return bool(_LISTA.search(url or ""))


def _datas_do_texto(texto: str) -> dict[str, str]:
    """'1º leilão / Abertura: dd/mm/aaaa a partir das hh:mm / Encerramento: ...' → data_praca1/2 (usa o encerramento)."""
    out: dict[str, str] = {}
    for m in _LEILAO_TXT.finditer(texto or ""):
        n = m.group(1)
        dia, hora = (m.group(4), m.group(5)) if m.group(4) else (m.group(2), m.group(3))
        if not dia:
            continue
        d, mes, a = dia.split("/")
        out[f"data_praca{n}"] = f"{a}-{int(mes):02d}-{int(d):02d}T{(hora or '00:00').zfill(5)}"
    return out


def ler(html: str, texto: str = "", url: str = "") -> dict | object | None:
    return ler_com_motivo(html, texto, url)[0]


_IMG_EXT = re.compile(r"\.(?:jpe?g|png|webp)(?:\?|$)", re.I)
_FOTO_RUIM = re.compile(r"logo|favicon|default|placeholder|brand|sem-?foto|no-?image|banner|avatar|\.svg", re.I)


def _fotos_var_lote(lote: dict) -> list[str]:
    """Fotos do JSON embutido (Leilão PRO e afins): lista de arquivos do bem; senão a imagem de capa."""
    bem = lote.get("bem") or {}
    achadas: list[str] = []

    def add(u: Any) -> None:
        if isinstance(u, str) and u.startswith("http") and not _FOTO_RUIM.search(u) and u not in achadas:
            achadas.append(u)

    for a in bem.get("arquivos") or []:
        if isinstance(a, dict) and (_IMG_EXT.search(a.get("url") or "") or str(a.get("mimetype") or a.get("type") or "").startswith("image")):
            add(a.get("url"))
    for origem in (bem.get("image"), ((lote.get("leilao") or {}).get("stats") or {}).get("lote", {}).get("bem", {}).get("image") if isinstance((lote.get("leilao") or {}).get("stats"), dict) else None):
        if isinstance(origem, dict):
            for tam in ("full", "min", "thumb"):
                if isinstance(origem.get(tam), dict) and origem[tam].get("url"):
                    add(origem[tam]["url"])
                    break
    return achadas[:20]


def fotos_genericas(html: str, url: str = "") -> list[str]:
    """Reserva para páginas sem leitor próprio: a imagem de capa (og:image / twitter:image), se não for logo."""
    s = BeautifulSoup(html, "lxml")
    achadas: list[str] = []
    for m in s.find_all("meta"):
        if (m.get("property") or m.get("name") or "").lower() in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image"):
            c = urljoin(url or "", (m.get("content") or "").strip())
            if c.startswith("http") and not _FOTO_RUIM.search(c) and c not in achadas:
                achadas.append(c)
    return achadas[:3]


def ler_com_motivo(html: str, texto: str = "", url: str = "") -> tuple[dict | object | None, str]:
    """Como `ler`, mas devolve também o motivo quando não leu (para diagnóstico no comando `testar`)."""
    lote = extrair_var_lote(html)
    if not lote and "lv-lote-pagina" in html:
        return ler_lancevip(html, url)
    if not lote and "cdn.frazaoleiloes.com.br" in html and "Informações sobre o Lote" in html:
        return ler_frazao(html, url)
    if not lote and "/evento/anuncio/" in (url or "") and "Comitente" in html:
        return ler_leilaovip(html, url)
    if not lote and "cdn.grupolance.com.br" in html and "product-instance" in html:
        return ler_grupolance(html, url)
    if not lote and "v2-seo-snapshot" in html:
        return ler_leilotech(html, url)
    if not lote and "Mais detalhes do lote" in html and "/lote/lote-" in (url or ""):
        return ler_casadeleiloes(html, url)
    if not lote and "Encerramento, valores e lances" in html and "idLote=" in (url or ""):
        return ler_sfrazao(html, url)
    if not lote and "__NUXT_DATA__" in html and "dadosLotes-" in html:
        return ler_leiloesjudiciais(html, url)
    if not lote and re.search(r"/sale/detail|/lotes/\d+", url or "") and ("cdn-biasi" in html or "cdn.biasileiloes.com" in html) and "Informações sobre o Lote" in html:
        return ler_biasi(html, url)
    if not lote and re.search(r"/item/\d+/detalhes", url or "") and "Voltar a Lista" in html:
        return ler_itemleilao(html, url)
    if not lote and "borda-branca-produto" in html and "subtit-produto" in html:
        return ler_smart(html, url)
    if not lote:
        return None, "sem JSON embutido (var lote)"
    venda_direta = "/oferta/venda-direta/" in (url or "")
    categoria_url, sub_url = _categoria_da_url(url)
    if categoria_url and categoria_url != "imoveis":
        return NAO_IMOVEL, "categoria da URL não é imóvel"
    bem = lote.get("bem") or {}
    leilao = lote.get("leilao") or {}
    titulo = _txt(bem.get("siteTitulo")) or _txt(lote.get("descricao")) or _txt(bem.get("descricao"))
    tipo_nome = ""
    tp = bem.get("tipo")
    if isinstance(tp, dict):
        tipo_nome = tp.get("nome") or ""
    tipo_pai = bem.get("tipoPai") or ""
    categoria = simplificar(f"{tipo_pai} {tipo_nome}")
    if categoria.strip() and _NAO_IMOVEL.search(categoria):
        return NAO_IMOVEL, "tipo do bem não é imóvel"
    base = simplificar(f"{categoria} {titulo} {sub_url or ''}")
    if categoria_url != "imoveis" and not _IMOVEL.search(base):
        if _NAO_IMOVEL.search(base):
            return NAO_IMOVEL, "título é de veículo/equipamento"
        return None, "sem sinal claro de imóvel no tipo/título"
    # 1 = aberto; 8 = venda direta ativa (recebe propostas), só aceito em URL de venda direta.
    # (depois das checagens de tipo: lote que não é imóvel é descartado qualquer que seja o status, sem gastar IA)
    if lote.get("status") != 1 and not (venda_direta and lote.get("status") == 8):
        return None, f"status do lote = {lote.get('status')!r} (só 1=aberto é lido sem IA)"
    cidade, uf, bairro = _local(bem, titulo, texto)
    if not (cidade and uf):
        return None, f"sem cidade/UF (título: {titulo[:80]!r})"
    descricao = _txt(bem.get("siteDescricao")) or _txt(bem.get("descricao")) or _txt(lote.get("descricao"))
    imovel = bem.get("imovel") or {}
    ocupado = imovel.get("ocupado") if isinstance(imovel, dict) else None
    sub_tipo = (sub_url or "").replace("-", " ")
    campos: dict[str, Any] = {
        "id_externo": lote.get("id"),
        "titulo": titulo,
        "descricao": descricao,
        "tipo": tipo_nome or tipo_pai or sub_tipo or None,
        "modalidade": "judicial" if leilao.get("judicial") is True else "extrajudicial" if leilao.get("judicial") is False else None,
        "status": "aberto",
        "uf": uf, "cidade": cidade, "bairro": bairro,
        "endereco": bem.get("endereco") or None,
        "cartorio": bem.get("cartorio") or None,
        "processo": bem.get("processoNumero") or None,
        "valor_avaliacao": _valor(lote.get("valorAvaliacao")),
        "valor_praca1": _valor(lote.get("valorInicial")),
        "valor_praca2": _valor(lote.get("valorInicial2")),
        "data_praca1": _data(leilao.get("dataFimPraca1") or leilao.get("data1")),
        "data_praca2": _data(leilao.get("dataFimPraca2") or leilao.get("data2")),
        "ocupacao": "ocupado" if ocupado is True else "desocupado" if ocupado is False else None,
        "aceita_parcelamento": leilao.get("permitirParcelamento") if isinstance(leilao.get("permitirParcelamento"), bool) else None,
        "leiloeiro": (leilao.get("leiloeiro") or {}).get("nome") if isinstance(leilao.get("leiloeiro"), dict) else None,
        "fotos": _fotos_var_lote(lote),
        "dados": {"extraido_por": "json_embutido"},
    }
    for k, v in _datas_do_texto(texto).items():  # sites sem datas no JSON: lê "1º leilão / 2º leilão" do texto
        if not campos.get(k):
            campos[k] = v
    if venda_direta:  # sem leilão/praças: o valor mínimo de proposta é o preço de entrada
        campos["valor_praca1"] = _valor(lote.get("valorAtual")) or campos["valor_praca1"]
        for k in ("valor_praca2", "data_praca1", "data_praca2"):
            campos.pop(k, None)
        campos["modalidade"] = "venda_direta"
    if not campos["valor_praca1"] and not campos["valor_avaliacao"]:
        return None, "sem nenhum valor"
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Lance VIP (lancevip.com.br): página de lote renderizada no servidor, com rótulos <dt>/<dd>.

_REAIS = re.compile(r"R\$\s*([\d.]+,\d{2})")
_PRACA = re.compile(
    r"([12])\s*[ªa]\s*pra[çc]a\s+(\d{2}/\d{2}/\d{4})\s+(\d{1,2}:\d{2})\s+R\$\s*([\d.]+,\d{2})(\s+em vigor)?", re.I)


def _num(br: str | None) -> float | None:
    try:
        return _valor(br.replace(".", "").replace(",", ".")) if br else None
    except AttributeError:
        return None


def ler_lancevip(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    for x in s(["script", "style"]):
        x.decompose()
    rot: dict[str, str] = {}
    for dt in s.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd:
            rot[simplificar(dt.get_text(" ", strip=True))] = dd.get_text(" ", strip=True)
    categoria = rot.get("categoria", "")
    cat = simplificar(categoria)
    if cat and _NAO_IMOVEL.search(cat):
        return NAO_IMOVEL, f"categoria '{categoria}' não é imóvel"
    h1 = s.find("h1")
    titulo = _txt(h1.get_text(" ", strip=True)) if h1 else ""
    if not (cat and _IMOVEL.search(cat)):
        return None, f"categoria sem sinal claro de imóvel: {categoria!r}"
    sit = s.select_one(".lv-situacao")
    if not sit or "aberto" not in simplificar(sit.get_text(" ", strip=True)):
        return None, f"situação não é 'aberto para lances': {sit.get_text(' ', strip=True) if sit else None!r}"
    cidade, uf = (rot.get("cidade") or "").strip(), normalizar_uf(rot.get("uf"))
    if not (cidade and uf):
        return None, "sem cidade/UF nos rótulos"
    campos: dict[str, Any] = {
        "titulo": titulo,
        "tipo": categoria,
        "status": "aberto",
        "uf": uf, "cidade": cidade,
        "valor_avaliacao": _num((_REAIS.search(rot.get("avaliacao", "")) or [None, None])[1]),
        "processo": None,
        "dados": {"extraido_por": "html_lancevip", "vara": rot.get("vara")},
    }
    m = re.search(r"/leilao/(\d+)/lote/(\d+)", url or "")
    if m:
        campos["id_externo"] = f"{m.group(1)}-{m.group(2)}"
    mod = simplificar(rot.get("modalidade", ""))
    if "judicial" in mod:
        campos["modalidade"] = "judicial"
    elif "venda direta" in mod:
        campos["modalidade"] = "venda_direta"
    # descrição: bloco logo após o título "Descrição do bem"
    for h in s.find_all(["h2", "h3", "h4"]):
        if simplificar(h.get_text(" ", strip=True)).startswith("descricao do bem"):
            alvo = h.find_next_sibling() or h.parent
            campos["descricao"] = _txt(alvo.get_text("\n", strip=True))
            break
    pr = s.select_one(".lv-pracas")
    vigente = None
    if pr:
        for n, dia, hora, val, vig in _PRACA.findall(pr.get_text(" ", strip=True)):
            d, mes, a = dia.split("/")
            campos[f"data_praca{n}"] = f"{a}-{mes}-{d}T{hora.zfill(5)}"
            campos[f"valor_praca{n}"] = _num(val)
            if vig:
                vigente = _num(val)
    lv = s.select_one(".lv-lote-valores")
    if vigente is None and lv:
        r = _REAIS.search(lv.get_text(" ", strip=True))
        vigente = _num(r.group(1)) if r else None
    if vigente:
        campos["lance_minimo"] = vigente
    par = rot.get("parcelamento", "")
    if par:
        campos["aceita_parcelamento"] = True
    foto = s.select_one(".lv-lote-capa-foto") or s.select_one(".lv-lote-capa img")
    src = (foto.get("src") if foto and foto.name == "img" else (foto.find("img").get("src") if foto and foto.find("img") else None))
    if src and "suporteleiloes" in src:
        bem = re.search(r"/bens/(\d+)/", src)
        mesmas = [i.get("src") for i in s.find_all("img") if bem and f"/bens/{bem.group(1)}/" in (i.get("src") or "")]
        campos["fotos"] = list(dict.fromkeys([src, *mesmas]))[:20]  # outras fotos da página são de lotes parecidos
    if not (campos.get("valor_avaliacao") or campos.get("lance_minimo")):
        return None, "sem nenhum valor"
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Leiloaria Smart (leiloariasmart.com.br/imovel/N): HTML do servidor com blocos "Primeira praça / Segunda praça".

_PRACA_SMART = re.compile(r"^(primeira praca|segunda praca|praca unica)\s*:?$")
_DATA_SMART = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*(?:às|as)?\s*(\d{1,2}:\d{2})", re.I)


def ler_smart(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l for l in s.get_text("\n", strip=True).split("\n") if l]

    def depois(rotulo: str) -> str | None:
        for i, l in enumerate(linhas):
            if simplificar(l).rstrip(":") == rotulo and i + 1 < len(linhas):
                return linhas[i + 1]
        return None

    tipo = depois("tipo")
    try:
        i_desc = linhas.index("Descrição")
    except ValueError:
        return None, "sem bloco 'Descrição'"
    titulo = linhas[i_desc - 1] if i_desc >= 1 else ""
    cat_linha = linhas[i_desc - 2] if i_desc >= 2 else ""
    ref = simplificar(f"{tipo or ''} {cat_linha}")
    if ref.strip() and _NAO_IMOVEL.search(ref):
        return NAO_IMOVEL, f"tipo '{tipo or cat_linha}' não é imóvel"
    if not _IMOVEL.search(ref):
        return None, f"tipo sem sinal claro de imóvel: {tipo!r}/{cat_linha!r}"
    if "O LEILÃO TERMINA EM:" not in linhas:
        return None, "sem contagem regressiva (lote possivelmente encerrado)"
    campos: dict[str, Any] = {"titulo": titulo, "tipo": tipo or cat_linha.lower(), "status": "aberto",
                              "dados": {"extraido_por": "html_smart", "comitente": depois("comitente")}}
    vigente = None
    for el in s.select(".subtit-produto"):
        rot = simplificar(el.get_text(" ", strip=True))
        if not _PRACA_SMART.match(rot):
            continue
        bloco = el.find_next_sibling("div")
        if not bloco:
            continue
        n = "2" if "segunda" in rot else "1"
        m = _DATA_SMART.search(bloco.get_text(" ", strip=True))
        r = _REAIS.search(bloco.get_text(" ", strip=True))
        if m:
            campos[f"data_praca{n}"] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{m.group(4).zfill(5)}"
        if r:
            campos[f"valor_praca{n}"] = _num(r.group(1))
        encerrada = "through" in (el.get("class") or []) or "through" in (bloco.get("class") or [])
        if r and not encerrada and vigente is None:
            vigente = _num(r.group(1))
    if vigente is None:
        return None, "nenhuma praça em vigor"
    campos["lance_minimo"] = vigente
    loc = depois("localizacao")
    if loc:
        partes = [p.strip() for p in loc.split(",") if p.strip()]
        for k, p in enumerate(partes):
            if re.fullmatch(r"[A-Z]{2}", p) and normalizar_uf(p) and k >= 1:
                campos["uf"], campos["cidade"] = normalizar_uf(p), partes[k - 1]
                if k >= 3:
                    campos["bairro"] = partes[k - 2]
                campos["endereco"] = ", ".join(partes[:k - 1])
                break
    if not (campos.get("uf") and campos.get("cidade")):
        return None, f"sem cidade/UF na localização: {loc!r}"
    sit = simplificar(depois("situacao") or "")
    if sit.startswith("desocupado") or sit.startswith("livre"):
        campos["ocupacao"] = "desocupado"
    elif sit.startswith("ocupado"):
        campos["ocupacao"] = "ocupado"
    mat = depois("matricula")
    if mat and re.fullmatch(r"[\d.\-/ ]+", mat):
        campos["dados"]["matricula"] = mat
    ed = simplificar(next((linhas[j + 1] for j, l in enumerate(linhas) if l == "Edital do leilão" and j + 1 < len(linhas)), ""))
    if "extrajudicial" in ed or "fiduciaria" in ed:
        campos["modalidade"] = "extrajudicial"
    elif "judicial" in ed:
        campos["modalidade"] = "judicial"
    desc = [l for l in linhas[i_desc + 1:] if l not in ("Detalhes do Imóvel",)]
    fim = next((j for j, l in enumerate(desc) if l == "Detalhes do Imóvel"), None)
    corpo = linhas[i_desc + 1: linhas.index("Detalhes do Imóvel")] if "Detalhes do Imóvel" in linhas else desc[:30]
    campos["descricao"] = " ".join(corpo)
    m = re.search(r"/imovel/(\d+)", url or "")
    if m:
        campos["id_externo"] = m.group(1)
    fotos = [i["src"] for i in s.find_all("img") if "/_admin_/upload/" in (i.get("src") or "")]
    if fotos:
        campos["fotos"] = list(dict.fromkeys(fotos))
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Frazão Leilões (frazaoleiloes.com.br/lote/<id>-<slug>): texto livre, mas com linhas previsíveis.

_MESES = {m: i + 1 for i, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())}
_END_UF = re.compile(r",\s*([^,]+?),\s*([A-Z]{2})\s*$")
_CAB_LOCAL = re.compile(r"^([^/]+?)\s*/\s*([A-Z]{2})\s*-\s*(?:BAIRRO\s+|JARDIM\s+)?([^-]+?)\s*-\s", re.I)
_LEILAO_FRAZAO = re.compile(r"Leil[ãa]o:\s*(\d{2})/(\d{2})/(\d{4})\s*(?:às|as)\s*(\d{1,2})h(\d{2})", re.I)


def ler_frazao(html: str, url: str = "") -> tuple[dict | object | None, str]:
    from datetime import datetime
    from ..normalizar import FUSO, tipo as normalizar_tipo

    s = BeautifulSoup(html, "lxml")
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l for l in s.get_text("\n", strip=True).split("\n") if l]
    try:
        i_lote = next(i for i, l in enumerate(linhas) if re.fullmatch(r"Lote\s+[\d-]+", l))
        i_info = linhas.index("Informações sobre o Lote")
    except (StopIteration, ValueError):
        return None, "estrutura do lote não reconhecida"
    evento = linhas[i_lote - 1] if i_lote >= 1 else ""
    titulo = linhas[i_lote + 1] if i_lote + 1 < len(linhas) else ""
    endereco = linhas[i_lote + 2] if i_lote + 2 < len(linhas) else ""
    cabecalho = linhas[i_info + 1] if i_info + 1 < len(linhas) else ""
    try:
        fim = next(j for j in range(i_info + 1, len(linhas)) if linhas[j] in ("Envio de Proposta", "Consulte o edital e documentação"))
    except StopIteration:
        fim = min(len(linhas), i_info + 40)
    corpo = " ".join(linhas[i_info + 1: fim])
    base = simplificar(f"{titulo} {cabecalho} {corpo[:500]}")
    if _NAO_IMOVEL.search(simplificar(titulo)) and not _IMOVEL.search(simplificar(titulo)):
        return NAO_IMOVEL, f"título não é de imóvel: {titulo[:70]!r}"
    if not _IMOVEL.search(base):
        return None, f"sem sinal claro de imóvel: {titulo[:70]!r}"
    cidade = uf = bairro = None
    m = _CAB_LOCAL.match(cabecalho)
    if m and normalizar_uf(m.group(2)):
        cidade, uf, bairro = m.group(1).strip().title(), normalizar_uf(m.group(2)), m.group(3).strip().title()
    m = _END_UF.search(endereco)
    if m and normalizar_uf(m.group(2)):
        cidade, uf = m.group(1).strip(), normalizar_uf(m.group(2))
    if not (cidade and uf):
        return None, f"sem cidade/UF (endereço: {endereco[:70]!r})"
    if not bairro:  # linhas do tipo "Centro - Ituiutaba/MG - Sala comercial..."
        mb = re.compile(r"^([^-/\n]{2,40}?)\s*-\s*" + re.escape(cidade) + r"\s*/\s*" + uf + r"\b", re.I)
        bairro = next((m.group(1).strip() for l in linhas[i_info:fim] if (m := mb.match(l))), None)
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": corpo[:3000], "tipo": normalizar_tipo(None, re.sub(r"(?i)com\s+\d+\s+vagas?(?: de garagem)?", "", titulo), re.sub(r"(?i)com\s+\d+\s+vagas?(?: de garagem)?", "", cabecalho)),
        "uf": uf, "cidade": cidade, "bairro": bairro, "endereco": endereco,
        "status": "aberto", "dados": {"extraido_por": "html_frazao", "evento": evento},
    }
    ocup = simplificar(next((l for l in linhas[i_lote:i_lote + 8] if l.lower().startswith("imóvel ")), ""))
    if "desocupado" in ocup or "livre" in ocup:
        campos["ocupacao"] = "desocupado"
    elif "ocupado" in ocup or "locado" in ocup:
        campos["ocupacao"] = "ocupado"
    texto = "\n".join(linhas)
    n = "2" if re.match(r"\s*2\s*[ºo°]", evento) else "1"
    datas: dict[str, "datetime"] = {}

    def _marca(num: str, a: int, mes: int, d: int, hh: int, mm: str) -> None:
        campos[f"data_praca{num}"] = f"{a}-{mes:02d}-{d:02d}T{hh:02d}:{mm}"
        datas[num] = datetime(a, mes, d, hh, int(mm), tzinfo=FUSO)

    for m in re.finditer(r"([12])\s*[ºo°]\s*leil[ãa]o:\s*(\d{1,2}) de (\w+) de (\d{4}),?\s*(?:às|as)\s*(\d{1,2})h(\d{2})(?:[^R\n]{0,40}R\$\s*([\d.]+,\d{2}))?", texto, re.I):
        mes = _MESES.get(simplificar(m.group(3)))
        if mes:
            _marca(m.group(1), int(m.group(4)), mes, int(m.group(2)), int(m.group(5)), m.group(6))
            if m.group(7):
                campos[f"valor_praca{m.group(1)}"] = _num(m.group(7))
    if not datas:
        for m in re.finditer(r"(?:([12])\s*[ºo°]\s*)?leil[ãa]o:\s*(\d{2})/(\d{2})/(\d{4})\s*(?:às|as)\s*(\d{1,2})h(\d{2})", texto, re.I):
            _marca(m.group(1) or n, int(m.group(4)), int(m.group(3)), int(m.group(2)), int(m.group(5)), m.group(6))
    if datas and max(datas.values()) < datetime.now(FUSO):
        campos["status"] = "encerrado"
    for i, l in enumerate(linhas):
        if l.rstrip(":").lower() == "lance inicial" and i + 1 < len(linhas):
            r = _REAIS.search(linhas[i + 1])
            if r:
                campos["lance_minimo"] = campos[f"valor_praca{n}"] = _num(r.group(1))
            break
    a = re.search(r"avalia[çc][ãa]o[^R\n]{0,40}R\$\s*([\d.]+,\d{2})", texto, re.I)
    if a:
        campos["valor_avaliacao"] = _num(a.group(1))
    if not (campos.get("lance_minimo") or campos.get("valor_avaliacao")):
        return None, "sem nenhum valor"
    m = re.search(r"/lote/(\d+)", url or "")
    if m:
        campos["id_externo"] = m.group(1)
    fotos = [i.get("src") for i in s.find_all("img") if "/images/lot/" in (i.get("src") or "")]
    if fotos:
        campos["fotos"] = list(dict.fromkeys(fotos))[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Leilão VIP (leilaovip.com.br/evento/anuncio/<slug>-<id>): rótulos em linhas ("Status:", "Cidade:"...).

_DATA_HORA = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{1,2}:\d{2})")


def ler_leilaovip(html: str, url: str = "") -> tuple[dict | object | None, str]:
    from datetime import datetime
    from ..normalizar import FUSO

    s = BeautifulSoup(html, "lxml")
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l.strip() for l in s.get_text("\n", strip=True).split("\n") if l.strip()]

    def depois(rotulo: str, n: int = 1) -> str | None:
        for i, l in enumerate(linhas):
            if l.rstrip(":").strip().lower() == rotulo.lower() and i + n < len(linhas):
                return linhas[i + n]
        return None

    status = depois("Status") or ""
    st = simplificar(status)
    if st.startswith("aberto") or st.startswith("em breve"):
        status_lote = "aberto"
    elif st.startswith("suspens"):
        status_lote = "suspenso"
    else:  # encerrado, vendido, cancelado...: segue o caminho normal
        return None, f"status do lote: {status!r}"
    categoria = depois("Categoria") or ""
    titulo = depois("LOTE 1") if False else next((linhas[i + 1] for i, l in enumerate(linhas) if re.fullmatch(r"LOTE\s+\d+:", l, re.I)), "")
    ref = simplificar(f"{categoria} {titulo}")
    if _NAO_IMOVEL.search(simplificar(categoria)):
        return NAO_IMOVEL, f"categoria '{categoria}' não é imóvel"
    if not _IMOVEL.search(ref):
        return None, f"sem sinal claro de imóvel: {categoria!r} / {titulo[:60]!r}"
    cidade, uf = (depois("Cidade") or "").strip().title(), normalizar_uf(depois("Estado"))
    if not (cidade and uf):
        return None, "sem cidade/UF"
    endereco = depois("Endereço") or ""
    partes = [p.strip() for p in endereco.split(",") if p.strip()]
    campos: dict[str, Any] = {
        "titulo": titulo, "tipo": categoria, "status": status_lote, "uf": uf, "cidade": cidade,
        "endereco": endereco or None, "bairro": partes[-1].title() if len(partes) >= 3 else None,
        "processo": depois("Processo"), "leiloeiro": depois("Leiloeiro"),
        "dados": {"extraido_por": "html_leilaovip"},
    }
    tl = simplificar(depois("Tipo de Leilão") or "")
    campos["modalidade"] = "extrajudicial" if "extra" in tl else "judicial" if "judicial" in tl else None
    com = next((l for l in linhas if l.startswith("Comitente:")), "")
    if com:
        campos["dados"]["comitente"] = com.split(":", 1)[1].strip()
    cep = depois("CEP")
    if cep:
        campos["dados"]["cep"] = cep
    pracas: dict[str, tuple[str | None, float | None]] = {}
    for i, l in enumerate(linhas):
        m = re.fullmatch(r"([12])\s*[ºo°]\s*Leil[ãa]o", l, re.I)
        if m and i + 2 < len(linhas):
            d = _DATA_HORA.search(linhas[i + 1])
            r = _REAIS.search(linhas[i + 2])
            if d and r:
                pracas[m.group(1)] = (f"{d.group(3)}-{d.group(2)}-{d.group(1)}T{d.group(4).zfill(5)}", _num(r.group(1)))
    for n, (dt, val) in pracas.items():
        campos[f"data_praca{n}"], campos[f"valor_praca{n}"] = dt, val
    if len(pracas) == 2:
        campos["valor_avaliacao"] = pracas["1"][1]
    vigente = None
    for i, l in enumerate(linhas):
        if l == "Inicial":
            for k in linhas[i + 1: i + 4]:
                mm = re.fullmatch(r"(?:R\$\s*)?([\d.]+,\d{2})", k)
                if mm:
                    vigente = _num(mm.group(1))
                    break
            break
    if vigente is None and pracas:
        agora = datetime.now(FUSO)
        futuras = [v for _, (dt, v) in sorted(pracas.items()) if dt and datetime.fromisoformat(dt).replace(tzinfo=FUSO) >= agora]
        vigente = (futuras or [v for _, (_, v) in sorted(pracas.items())])[0 if futuras else -1]
    if vigente:
        campos["lance_minimo"] = vigente
    if not (campos.get("lance_minimo") or campos.get("valor_avaliacao")):
        return None, "sem nenhum valor"
    try:
        i0 = next(i for i, l in enumerate(linhas) if l == "Leiloeiro:" or l == "Leiloeiro") + 2
        campos["descricao"] = " ".join(linhas[i0: i0 + 40])[:3000]
    except StopIteration:
        pass
    m = re.search(r"-(\d+)/?$", (url or "").split("?")[0])
    if m:
        campos["id_externo"] = m.group(1)
    fotos = [i.get("src") for i in s.find_all("img") if "blob.core.windows.net/uploads" in (i.get("src") or "")]
    if fotos:
        campos["fotos"] = list(dict.fromkeys(fotos))[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# SFrazão (sfrazao.com.br): site PHP próprio, página de lote (lote.php?idLote=N) com rótulos em texto.

_CID_UF = re.compile(r"(?:,|\b(?i:em)\b|[-–])\s*([A-ZÀ-Úa-zà-ú][^,/\-–()]*?)\s*[/-]\s*([A-Z]{2})\b")


def _cidade_uf_texto(txt: str) -> tuple[str | None, str | None]:
    for m in reversed(list(_CID_UF.finditer(txt or ""))):
        uf = normalizar_uf(m.group(2))
        if uf:
            return m.group(1).strip(), uf
    return None, None


def ler_sfrazao(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    imgs = [i.get("src") for i in s.find_all("img") if "/fotos/" in (i.get("src") or "") and "snapshot" not in (i.get("src") or "")]
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l.strip() for l in s.get_text("\n", strip=True).split("\n") if l.strip()]

    def depois(rotulo: str, ini: int = 0) -> str | None:
        for i in range(ini, len(linhas) - 1):
            if linhas[i].rstrip(":").strip().lower() == rotulo.lower():
                return linhas[i + 1]
        return None

    try:
        i_desc = linhas.index("Descrição do lote")
    except ValueError:
        return None, "sem 'Descrição do lote'"
    status = linhas[i_desc - 1] if i_desc else ""
    st = simplificar(status)
    if st in ("aberto para lances", "em leilao"):
        status_lote = "aberto"
    elif st in ("vendido", "retirado", "sem licitantes", "cancelado", "encerrado", "arrematado", "condicional"):
        status_lote = "encerrado"  # lote já fechado: grava como encerrado sem gastar IA
    elif st.startswith("suspens"):
        status_lote = "suspenso"
    else:
        return None, f"status do lote: {status!r}"
    titulo = _txt(linhas[i_desc + 1]) if i_desc + 1 < len(linhas) else ""
    fim = linhas.index("Localização do bem") if "Localização do bem" in linhas else len(linhas)
    descricao = " ".join(l for l in linhas[i_desc + 2:fim] if l not in ("Dados do processo",))
    descricao = descricao.split("Dados do processo")[0].strip()
    if (len(titulo) <= 3 or re.fullmatch(r"[\d.\s-]+", titulo)) and descricao:  # sublotes 'A', 'B', 'C': o que vale é o começo da descrição
        titulo = f"{titulo} - {descricao[:110]}".strip(" -")
    sinal = simplificar(titulo)
    if _NAO_IMOVEL.search(sinal):
        return NAO_IMOVEL, "título não é imóvel"
    if not _IMOVEL.search(sinal):
        return None, f"sem sinal claro de imóvel no título: {titulo[:60]!r}"
    endereco = depois("Endereço", fim) or ""
    bloco = " ".join(linhas[fim:fim + 6])  # 'Endereço: ..., Bairro: X Cidade: Y UF: SP CEP: ...'
    cidade = uf = None
    mc = re.search(r"Cidade:\s*(.+?)\s+UF:\s*([A-Za-z]{2})\b", bloco)
    if mc and normalizar_uf(mc.group(2).upper()):
        cidade, uf = mc.group(1).strip().title(), normalizar_uf(mc.group(2).upper())
    if not (cidade and uf):
        cidade, uf = _cidade_uf_texto(endereco)
    if not (cidade and uf):
        cidade, uf = _cidade_uf_texto(titulo)
    if not (cidade and uf):
        return None, f"sem cidade/UF (endereço: {endereco[:60]!r}; título: {titulo[:60]!r})"
    ini_val = linhas.index("Encerramento, valores e lances") if "Encerramento, valores e lances" in linhas else 0
    aval = _num((_REAIS.search(depois("Avaliação", ini_val) or "") or [None, None])[1])
    minimo = _num((_REAIS.search(depois("Lance Mínimo", ini_val) or "") or [None, None])[1])
    if not (aval or minimo):
        return None, "sem nenhum valor"
    data = None
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})\s+a partir das\s+(\d{1,2}:\d{2})", depois("Encerramento", ini_val) or "")
    if m:
        data = f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{m.group(4).zfill(5)}"
    proc = depois("Processo", i_desc)
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": descricao[:4000], "tipo": None, "status": status_lote,
        "uf": uf, "cidade": cidade,
        "endereco": endereco.strip(" .") or None,
        "processo": proc if proc and re.match(r"[\d.-]{10,}", proc) else None,
        "valor_avaliacao": aval, "valor_praca1": minimo or aval, "data_praca1": data,
        "dados": {"extraido_por": "html_sfrazao"},
    }
    if "judicial" in simplificar(depois("Tipo") or ""):
        campos["modalidade"] = "judicial"
    mid = re.search(r"idLote=(\d+)", url or "")
    if mid:
        campos["id_externo"] = mid.group(1)
    if imgs:
        campos["fotos"] = list(dict.fromkeys("https://www.sfrazao.com.br/" + i.lstrip("./") for i in imgs))[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Casa de Leilões (casadeleiloes.com.br, ASP.NET): /lote/lote-NN/<slug>/<id>, categoria em "- IMÓVEL URBANO » TERRENO".

def ler_casadeleiloes(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l.strip() for l in s.get_text("\n", strip=True).split("\n") if l.strip()]
    i_cat = next((i for i, l in enumerate(linhas) if re.match(r"^-\s*[A-ZÀ-Ú][A-ZÀ-Ú ]*»", l)), None)
    if i_cat is None:
        return None, "sem linha de categoria"
    categoria = linhas[i_cat].lstrip("- ").strip()
    cat = simplificar(categoria)
    if "imove" not in cat:
        return NAO_IMOVEL, f"categoria '{categoria}' não é imóvel"
    titulo = _txt(linhas[i_cat - 2]) if i_cat >= 2 else ""
    st_ln = next((l for l in linhas if l.startswith("Status:")), "")
    if "em leilao" not in simplificar(st_ln):
        return None, f"status do lote: {st_ln!r}"

    def depois(rotulo: str) -> str | None:
        for i, l in enumerate(linhas):
            if l.rstrip(":").strip().lower() == rotulo.lower() and i + 1 < len(linhas):
                return linhas[i + 1]
        return None

    uf_nome = simplificar(depois("Local") or "")
    uf = normalizar_uf(uf_nome.upper()) if uf_nome else None
    cidade, uf_t = _cidade_uf_texto(titulo)
    if uf_t and (not uf or uf == uf_t):
        uf = uf_t
    else:
        cidade = None
    if uf and not cidade:  # título termina em "... EM <CIDADE>" (UF vem do campo Local)
        mt = re.search(r"\bem\s+([^,.;/()\d]{3,40}?)\s*[.]?\s*$", titulo, re.I)
        cidade = mt.group(1).strip() if mt else None
    if not (cidade and uf):
        return None, f"sem cidade/UF (título: {titulo[:70]!r}; local: {uf_nome!r})"
    lance = _num((_REAIS.search(depois("Lance inicial") or "") or [None, None])[1])
    if not lance:
        return None, "sem valor (lance inicial)"
    data = None
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{1,2}:\d{2})", depois("Encerramento") or "")
    if m:
        data = f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{m.group(4).zfill(5)}"
    i_det = next((i for i, l in enumerate(linhas) if l.startswith("Descrição")), None)
    descricao = " ".join(linhas[i_det + 1:i_det + 40])[:4000] if i_det is not None else ""
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": descricao, "tipo": categoria.split("»")[-1].strip().lower() or None,
        "status": "aberto", "uf": uf, "cidade": cidade,
        "valor_praca1": lance, "data_praca1": data,
        "dados": {"extraido_por": "html_casadeleiloes"},
    }
    ma = re.search(r"avalia[çc][ãa]o[^R]{0,80}R\$\s*([\d.]+,\d{2})", descricao, re.I)
    if ma:
        campos["valor_avaliacao"] = _num(ma.group(1))
    mid = re.search(r"/(\d+)/?$", url or "")
    if mid:
        campos["id_externo"] = mid.group(1)
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Leilotech (sites <leiloeiro>.com.br em app JS): o servidor entrega um "snapshot SEO" (<section class="v2-seo-snapshot">)
# com título, status, avaliação, situação e descrição. NÃO traz datas de praça nem lance (a API /go/graphql é fechada).

def ler_leilotech(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    snap = s.select_one("section.v2-seo-snapshot")
    if not snap:
        return None, "sem snapshot SEO"
    h1 = snap.find("h1")
    titulo = _txt(h1.get_text(" ", strip=True)) if h1 else ""
    if " - " in titulo:  # 'Nome do Leiloeiro - Título do lote'
        titulo = titulo.split(" - ", 1)[1].strip()
    rot: dict[str, str] = {}
    for dt in snap.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd:
            rot[simplificar(dt.get_text(" ", strip=True))] = dd.get_text(" ", strip=True)
    secs = {simplificar(h.get_text(" ", strip=True)): h.find_next_sibling("p") for h in snap.find_all("h2")}
    desc_p = secs.get("descricao")
    descricao = _txt(desc_p.get_text(" ", strip=True)) if desc_p else ""
    sinal = simplificar(f"{titulo} {rot.get('categoria', '')}")
    if _NAO_IMOVEL.search(sinal):
        return NAO_IMOVEL, "título/categoria não é imóvel"
    if not _IMOVEL.search(sinal):
        return None, f"sem sinal claro de imóvel no título: {titulo[:60]!r}"
    if simplificar(rot.get("status", "")) not in ("ativo", "aberto"):
        return None, f"status do lote: {rot.get('status')!r}"
    cidade = uf = None
    for txt in (rot.get("leilao", ""), titulo, descricao[:600]):
        cidade, uf = _cidade_uf_texto(txt)
        if cidade and uf:
            break
    if not (cidade and uf):
        return None, f"sem cidade/UF (título: {titulo[:70]!r})"
    aval = _valor(_num_br(rot.get("avaliacao", "")))
    if not aval:
        return None, "sem avaliação"
    sit = simplificar(rot.get("situacao", ""))
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": descricao[:4000], "tipo": None, "status": "aberto",
        "uf": uf, "cidade": cidade, "valor_avaliacao": aval, "valor_praca1": aval,
        "ocupacao": "desocupado" if sit == "desocupado" else "ocupado" if sit == "ocupado" else None,
        "dados": {"extraido_por": "html_leilotech", "sem_data_praca": True},
    }
    mid = re.search(r"/lote/(\d+)", url or "")
    if mid:
        campos["id_externo"] = mid.group(1)
    og = s.find("meta", attrs={"property": "og:image"})
    if og and og.get("content"):
        campos["fotos"] = [og["content"]]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


def _num_br(txt: str) -> str | None:
    """'R$ 300000.00' (ponto decimal, sem milhar) ou 'R$ 300.000,00' → '300000.00'."""
    m = re.search(r"R\$\s*([\d.,]+)", txt or "")
    if not m:
        return None
    v = m.group(1)
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    return v


# ---------------------------------------------------------------------------------------------
# Leilões Judiciais (leiloesjudiciais.com.br e os sites de leiloeiros que usam a mesma plataforma, ex.:
# leiloesjudiciaismg.com.br): página Nuxt com os dados do lote num bloco JSON (`__NUXT_DATA__`, formato "devalue":
# uma lista em que cada valor aponta para outras posições da lista). O texto visível da página é quase só o menu.

_NUXT_DATA = re.compile(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', re.S)


def _nuxt_resolver(arr: list, i: int, nivel: int = 0) -> Any:
    """Desfaz o formato devalue do Nuxt: cada valor é o índice de outra posição da lista (negativo = indefinido/nulo)."""
    if not isinstance(i, int) or i < 0 or i >= len(arr):
        return None
    v = arr[i]
    if nivel > 12:
        return None
    if isinstance(v, dict):
        return {k: _nuxt_resolver(arr, x, nivel + 1) for k, x in v.items()}
    if isinstance(v, list):
        if v and isinstance(v[0], str):
            if v[0] in ("ShallowReactive", "Reactive", "Ref", "ShallowRef", "EmptyShallowRef", "EmptyRef") and len(v) == 2:
                return _nuxt_resolver(arr, v[1], nivel + 1)
            if v[0] == "Date" and len(v) == 2:
                return v[1]
            return None  # Set/Map/outros: não usados aqui
        return [_nuxt_resolver(arr, x, nivel + 1) for x in v]
    return v


def _dados_nuxt(html: str) -> dict:
    m = _NUXT_DATA.search(html)
    if not m:
        return {}
    try:
        arr = json.loads(m.group(1))
        raiz = _nuxt_resolver(arr, 1)
    except (ValueError, RecursionError):
        return {}
    dados = (raiz or {}).get("data") if isinstance(raiz, dict) else None
    return dados if isinstance(dados, dict) else {}


def ler_leiloesjudiciais(html: str, url: str = "") -> tuple[dict | object | None, str]:
    dados = _dados_nuxt(html)
    chave_lote = next((k for k in dados if k.startswith("dadosLotes-")), None)
    lote = ((dados.get(chave_lote) or {}).get("lote")) if chave_lote else None
    if not isinstance(lote, dict):
        return None, "sem dadosLotes no __NUXT_DATA__"
    categoria = simplificar(f"{lote.get('nm_categoria') or ''} {lote.get('nm_segmento') or ''}")
    if "imove" not in categoria:
        return NAO_IMOVEL, f"categoria do lote é {lote.get('nm_categoria')!r}"
    titulo = _txt(lote.get("nm_titulo_lote")) or ""
    descricao = _txt(BeautifulSoup(lote.get("nm_descricao") or "", "lxml").get_text(" ", strip=True)) or ""
    st = simplificar(lote.get("nm_statuslote"))
    if lote.get("statuslote_id") == 1 or st.startswith("aberto"):
        status = "aberto"
    elif re.search(r"encerrad|vendid|arrematad|cancelad|retirad|nao vendid|sem licitante|deserto", st):
        status = "encerrado"
    elif "suspens" in st:
        status = "suspenso"
    else:
        return None, f"status do lote: {lote.get('nm_statuslote')!r}"
    cidade, uf = _txt(lote.get("nm_cidade")), normalizar_uf(lote.get("nm_estado"))
    if not (cidade and uf):
        return None, "sem cidade/UF"
    def valor(v: Any) -> float | None:  # "140000.00" (ponto decimal), diferente do "140.000,00" que _num lê
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None

    avaliacao, lance = valor(lote.get("vl_lanceminimo")), valor(lote.get("vl_lanceinicial"))  # a página rotula vl_lanceminimo de "Avaliação"
    if not (avaliacao or lance):
        return None, "sem nenhum valor"
    leilao = (dados.get(next((k for k in dados if k.startswith("dadosLeilao-")), "")) or {})

    def data(dia: Any, hora: Any) -> str | None:
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", str(dia or ""))
        h = re.match(r"(\d{1,2}):(\d{2})", str(hora or ""))
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{int(h.group(1)):02d}:{h.group(2)}" if m and h else None

    fotos = []
    for f in lote.get("fotos") or []:
        if not isinstance(f, dict):
            continue
        # 'tamanho' só traz os nomes das pastas de miniaturas ("640x480"); a foto grande é o mesmo arquivo nessa pasta
        grande = (f.get("tamanho") or {}).get("thumb_grande") if isinstance(f.get("tamanho"), dict) else None
        base, arq = f.get("nm_path_incompleto"), f.get("nm_path")
        u = f"{base}{grande}/{arq}" if grande and base and arq and str(base).startswith("http") else f.get("nm_path_completo")
        if isinstance(u, str) and u.startswith("http") and u not in fotos:
            fotos.append(u)
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": descricao[:4000], "status": status, "uf": uf, "cidade": cidade,
        "tipo": normalizar_tipo(lote.get("nm_subcategoria"), titulo, descricao[:300]),
        "valor_avaliacao": avaliacao, "lance_minimo": lance,
        "valor_praca1": avaliacao, "data_praca1": data(leilao.get("dt_formatada"), leilao.get("hr_formatada")),
        "valor_praca2": valor(lote.get("vl_lanceinicialsegundoleilao")) or lance,
        "data_praca2": data(leilao.get("dt_segundoleilao_data"), leilao.get("dt_segundoleilao_hora")),
        "leiloeiro": _txt(lote.get("nm_leiloeiro")),
        "id_externo": str(lote.get("lote_id") or ""),
        "fotos": fotos[:20],
        "dados": {"extraido_por": "nuxt_leiloesjudiciais"},
    }
    if lote.get("nu_parcelas") and lote.get("nu_parcelas") > 1:
        campos["aceita_parcelamento"] = True
    return {k: v for k, v in campos.items() if v not in (None, "", [])}, ""



# ---------------------------------------------------------------------------------------------
# Biasi Leilões (biasileiloes.com.br, ASP.NET): /sale/detail?id=N. O site lista os lotes por AJAX (/Sale/LotList?id=<leilão>).
# A página do lote traz título, endereço "Rua X, 380, Bairro, Cidade/UF", datas das praças, "Lance Inicial" e a situação.

_DATA_BIASI = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s+\S*s\s+(\d{1,2})h(\d{2})")


def ler_biasi(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    imgs = [i.get("src") for i in s.find_all("img") if "/images/lot/" in (i.get("src") or "")]
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l.strip() for l in s.get_text("\n", strip=True).split("\n") if l.strip()]
    idx = [i for i, l in enumerate(linhas) if re.fullmatch(r"Lote\s+\d+", l)]
    if not idx or idx[-1] + 2 >= len(linhas):
        return None, "sem cabeçalho 'Lote NNN'"
    i0 = idx[-1]
    titulo = _txt(linhas[i0 + 1])
    endereco = _txt(linhas[i0 + 2])
    ate = linhas[i0 + 3:i0 + 40]

    def com(prefixo: str) -> str | None:
        return next((l for l in ate if l.lower().startswith(prefixo.lower())), None)

    status = next((l for l in ate if re.fullmatch(r"(?:Liberado para Lance|Vendido|Arrematado|Encerrado|Cancelado|Suspenso|Retirado|Não Vendido|Aguardando.*)", l, re.I)), "")
    st = simplificar(status)
    if st == "liberado para lance":
        status_lote = "aberto"
    elif st in ("vendido", "arrematado", "encerrado", "cancelado", "retirado"):
        status_lote = "encerrado"
    elif st == "suspenso":
        status_lote = "suspenso"
    else:
        return None, f"status do lote: {status!r}"
    sinal = simplificar(titulo)
    if _NAO_IMOVEL.search(sinal):
        return NAO_IMOVEL, "título não é imóvel"
    if not _IMOVEL.search(sinal):
        return None, f"sem sinal claro de imóvel no título: {titulo[:60]!r}"
    cidade, uf = _cidade_uf_texto(endereco)
    if not (cidade and uf):
        cidade, uf = _cidade_uf_texto(titulo)
    if not (cidade and uf):
        return None, f"sem cidade/UF (endereço: {endereco[:60]!r}; título: {titulo[:60]!r})"
    lance = _num((_REAIS.search(com("Lance Inicial") or "") or [None, None])[1])
    if not lance:
        return None, "sem valor (Lance Inicial)"

    def data_da(prefixo: str) -> str | None:
        m = _DATA_BIASI.search(com(prefixo) or "")
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{m.group(4).zfill(2)}:{m.group(5)}" if m else None

    campos: dict[str, Any] = {
        "titulo": titulo, "status": status_lote, "uf": uf, "cidade": cidade, "endereco": endereco or None,
        "valor_praca1": lance, "data_praca1": data_da("1º Leilão") or data_da("1° Leilão"),
        "dados": {"extraido_por": "html_biasi"},
    }
    i_info = next((i for i, l in enumerate(linhas) if l == "Informações sobre o Lote"), None)
    if i_info is not None:
        ocup = next((l for l in linhas[i_info + 1:i_info + 3] if simplificar(l) in ("ocupado", "desocupado", "livre")), None)
        if ocup:
            campos["ocupacao"] = ocup.lower()
        fim = next((i for i, l in enumerate(linhas) if i > i_info and l in ("Classificação de Lances", "Forma de pagamento")), len(linhas))
        corpo = [l for l in linhas[i_info + 1:fim] if l not in ("Dê seu lance!", "Entrar no Auditório")]
        campos["descricao"] = " ".join(corpo)[:4000]
        for l in corpo:  # '2° Leilão | Quinta-feira, dia 15 de Outubro de 2026 às 15:00 horas | Lance Inicial R$ 385.709,87'
            if re.match(r"2\s*[°º]\s*Leil", l):
                v2 = _num((_REAIS.search(l.split("Lance Inicial")[-1]) or [None, None])[1])
                if v2:
                    campos["valor_praca2"] = v2
                campos["data_praca2"] = data_da("2º Leilão") or data_da("2° Leilão")

    # sale/detail?id=N (antigo) e /lotes/N/slug (atual) usam o mesmo N: o id_externo e o histórico se mantêm
    mid = re.search(r"[?&]id=(\d+)|/lotes/(\d+)", url or "")
    if mid:
        campos["id_externo"] = mid.group(1) or mid.group(2)
    if imgs:
        campos["fotos"] = list(dict.fromkeys(imgs))[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Grupo Lance: título no h1, um bloco ".product-instance" por praça (data de encerramento e valor inicial), avaliação e
# processo em ".product-detail". Autor, réu e a descrição não são lidos (podem ter nomes de pessoas).

def ler_grupolance(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    h1 = s.find("h1")
    coluna = h1.find_parent("div", class_="col-md-4") if h1 else None
    if coluna is None:
        return None, "sem título"
    titulo = _txt(h1.get_text(" ", strip=True))
    sinal = simplificar(titulo)
    if _NAO_IMOVEL.search(sinal):
        return NAO_IMOVEL, "título não é imóvel"
    if not _IMOVEL.search(sinal):
        return None, f"sem sinal claro de imóvel no título: {titulo[:60]!r}"

    situacao = coluna.select_one(".card-status")
    classes = set(situacao.get("class") or []) if situacao else set()
    if not classes & {"open", "waiting"}:
        return None, f"status do lote: {situacao.get_text(strip=True) if situacao else ''!r}"

    def detalhe(rotulo: str) -> str:
        for d in coluna.select(".product-detail"):
            texto = _txt(d.get_text(" ", strip=True))
            if texto.startswith(rotulo):
                return texto[len(rotulo):].strip()
        return ""

    def valor(texto: str) -> float | None:
        m = _REAIS.search(texto or "")
        return _num(m.group(1)) if m else None

    pracas: dict[int, tuple[float, str, bool]] = {}
    for bloco in coluna.select(".product-instance"):
        texto = _txt(bloco.get_text(" ", strip=True))
        m = re.search(r"Encerramento (?:([12])ª praça|do leilão)\s*(\d{2})/(\d{2})/(\d{4}) às (\d{2}):(\d{2})", texto, re.I)
        v = valor(texto[m.end():]) if m else None
        if m and v:
            n = int(m.group(1) or 1)
            data = f"{m.group(4)}-{m.group(3)}-{m.group(2)}T{m.group(5)}:{m.group(6)}"
            pracas[n] = (v, data, "active" in bloco.get("class", []))
    if 1 not in pracas:
        return None, "sem valor e data de praça"

    local = next((h for h in s.find_all("h2") if h.get_text(strip=True) == "Localização"), None)
    local = local.find_next_sibling("div") if local else None
    endereco = _txt(local.get_text(" ", strip=True)) if local else ""
    m = re.search(r",\s*([^,/]+?)\s*/\s*([A-Z]{2})\s*$", titulo)
    cidade, uf = (m.group(1), m.group(2)) if m else _cidade_uf_texto(titulo)
    if not (cidade and uf):
        partes = [p.strip() for p in endereco.split(",")]
        if len(partes) >= 2 and re.fullmatch(r"[A-Z]{2}", partes[-1]):
            cidade, uf = partes[-2], partes[-1]
    if not (cidade and uf):
        return None, f"sem cidade/UF no título: {titulo[:60]!r}"

    campos: dict[str, Any] = {
        "titulo": titulo, "status": "aberto", "cidade": cidade, "uf": uf, "endereco": endereco or None,
        "valor_avaliacao": valor(detalhe("Valor de avaliação")),
        "valor_praca1": pracas[1][0], "data_praca1": pracas[1][1],
        "lance_minimo": next((p[0] for p in pracas.values() if p[2]), None),
        "dados": {"extraido_por": "html_grupolance"},
    }
    if 2 in pracas:
        campos["valor_praca2"], campos["data_praca2"] = pracas[2][0], pracas[2][1]
    tipo = coluna.select_one(".product-card-type")
    if tipo:
        campos["modalidade"] = _txt(tipo.get_text(" ", strip=True)).lower()
    processo = re.search(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", detalhe("Processo"))
    if processo:
        campos["processo"] = processo.group(0)
    for icone, campo in (("total-area", "area_total"), ("useful-area", "area_privativa")):
        i = coluna.select_one(f"i.{icone}")
        m = re.match(r"([\d.]+(?:,\d+)?)\s*m", i.find_next_sibling("span").get_text(strip=True)) if i and i.find_next_sibling("span") else None
        if m:
            campos[campo] = m.group(1).replace(".", "").replace(",", ".")
    def absoluto(link: str) -> str:
        return "https:" + link if link.startswith("//") else link

    edital = next((a.get("href") for a in s.select(".documents a") if a.get_text(strip=True) == "Edital"), None)
    if edital and edital != "#":
        campos["edital_url"] = absoluto(edital)
    fotos = [absoluto(a.get("href")) for a in s.select(".product-gallery a.rsImg") if a.get("href")]
    if fotos:
        campos["fotos"] = list(dict.fromkeys(fotos))[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""


# ---------------------------------------------------------------------------------------------
# Plataforma "/item/<id>/detalhes" (Cravo Leilões, Central dos Leilões, Leiloeiros de Brasília e outros): rótulos em texto
# ("LANCE INICIAL", "Data 1º Leilão:", "Valor de Avaliação:", "Cidade:") e fotos em /bens/<n>/img-*.

_DATA_ITEM = re.compile(r"(\d{2})/(\d{2})/(\d{4})\D{0,6}(\d{1,2}):(\d{2})")


def ler_itemleilao(html: str, url: str = "") -> tuple[dict | object | None, str]:
    s = BeautifulSoup(html, "lxml")
    fotos = [i.get("src") or i.get("data-src") for i in s.find_all("img")]
    fotos += [a.get("href") for a in s.find_all("a")]
    fotos = [f for f in dict.fromkeys(fotos) if f and re.search(r"/bens/\d+/img-", f)]
    for x in s(["script", "style"]):
        x.decompose()
    linhas = [l.strip() for l in s.get_text("\n", strip=True).split("\n") if l.strip()]
    idx = [i for i, l in enumerate(linhas) if re.fullmatch(r"LOTE\s+\d+", l, re.I)]
    if not idx or idx[-1] + 2 >= len(linhas):
        return None, "sem cabeçalho 'LOTE NNN'"
    i0 = idx[-1]
    titulo = _txt(linhas[i0 + 1])
    topo = linhas[i0 + 1:i0 + 60]

    def depois(rotulo: str, ini: int = 0, lista: list[str] | None = None) -> str | None:
        lista = linhas if lista is None else lista
        for i in range(ini, len(lista) - 1):
            if lista[i].rstrip(":").strip().lower() == rotulo.lower():
                return lista[i + 1]
        return None

    def valor(txt: str | None) -> float | None:
        m = re.search(r"R\$\s*([\d.]+,\d{2})", txt or "")
        return _num(m.group(1)) if m else None

    def data(txt: str | None) -> str | None:
        m = _DATA_ITEM.search(txt or "")
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}T{m.group(4).zfill(2)}:{m.group(5)}" if m else None

    # situação: a linha logo depois do título (ou das fotos)
    status = next((l for l in topo[:6] if simplificar(l) in (
        "aberto para lances", "proposta", "sem licitante", "encerrado", "vendido", "arrematado", "cancelado", "suspenso",
        "condicional", "deserto", "fracassado", "em breve")), "")
    st = simplificar(status)
    d1 = data(depois("Data 1º Leilão") or depois("Data 1° Leilão")) or data(depois("Data do Leilão")) or data(depois("Envie sua proposta até"))
    if st in ("aberto para lances", "proposta", "em breve"):
        status_lote = "aberto"
    elif st == "sem licitante":
        # sem lances ainda: segue aberto se a data é futura ou "Em breve"; senão a rodada já passou
        status_lote = "aberto"
    elif st in ("encerrado", "vendido", "arrematado", "cancelado", "deserto", "fracassado", "condicional"):
        status_lote = "encerrado"
    elif st == "suspenso":
        status_lote = "suspenso"
    else:
        return None, f"status do lote: {status!r}"

    i_det = next((i for i, l in enumerate(linhas) if l == "Detalhes do Lote"), len(linhas) - 1)
    bloco = linhas[i_det:]
    cidade_txt = depois("Cidade", 0, bloco) or ""
    desc_ini = next((i for i, l in enumerate(bloco) if l.rstrip(":") == "Descrição"), None)
    descricao = " ".join(bloco[desc_ini + 1:desc_ini + 30])[:4000] if desc_ini is not None else ""
    sinal = simplificar(f"{titulo} {descricao[:300]}")
    if _NAO_IMOVEL.search(sinal):
        return NAO_IMOVEL, "título não é imóvel"
    if not _IMOVEL.search(sinal):
        return None, f"sem sinal claro de imóvel no título: {titulo[:60]!r}"
    cidade = uf = None
    mc = re.fullmatch(r"\s*(.+?)\s*/\s*([A-Za-z]{2})\s*", cidade_txt)  # 'Senhor do Bonfim/BA'
    if mc and normalizar_uf(mc.group(2).upper()):
        cidade, uf = mc.group(1).strip(), normalizar_uf(mc.group(2).upper())
    if not (cidade and uf):
        cidade, uf = _cidade_uf_texto(titulo)
    if not (cidade and uf):
        return None, f"sem cidade/UF (cidade: {cidade_txt[:40]!r}; título: {titulo[:60]!r})"
    aval = valor(depois("Valor de Avaliação"))
    v1 = valor(depois("Lance Inicial"))
    # praças: "Data 1º Leilão:" -> data; "Lance Inicial:" (com dois pontos) logo depois -> valor da praça
    v_praca1 = v_praca2 = None
    d2 = None
    for i, l in enumerate(linhas):
        m = re.match(r"Data\s+([12])[º°o]\s*Leil", l, re.I)
        if m:
            n = m.group(1)
            dt = data(linhas[i + 1] if i + 1 < len(linhas) else "")
            vl = next((valor(linhas[j + 1]) for j in range(i + 2, min(i + 5, len(linhas) - 1)) if linhas[j].lower() == "lance inicial:"), None)
            if n == "1":
                v_praca1 = vl
            else:
                v_praca2, d2 = vl, dt
    minimo = valor(depois("Valor Mínimo"))
    lance = v_praca1 or v1 or minimo
    if not lance:
        return None, "sem valor (lance inicial / valor mínimo)"
    texto_modo = simplificar(" ".join(topo))
    campos: dict[str, Any] = {
        "titulo": titulo, "descricao": descricao, "status": status_lote, "uf": uf, "cidade": cidade,
        "tipo": normalizar_tipo(titulo, descricao[:400]),  # título genérico ("Imóvel"): a descrição desempata
        "endereco": depois("Endereço", 0, bloco),
        "valor_avaliacao": aval, "valor_praca1": lance, "data_praca1": d1,
        "valor_praca2": v_praca2, "data_praca2": d2,
        "comitente": depois("Comitente", 0, bloco),
        "processo": None,
        "dados": {"extraido_por": "html_itemleilao"},
    }
    if "leilao judicial" in texto_modo or "alienacao judicial" in texto_modo:
        campos["modalidade"] = "judicial"
    elif "extrajudicial" in texto_modo:
        campos["modalidade"] = "extrajudicial"
    mid = re.search(r"/item/(\d+)/", url or "")
    if mid:
        campos["id_externo"] = mid.group(1)
    if fotos:
        campos["fotos"] = fotos[:20]
    return {k: v for k, v in campos.items() if v not in (None, "")}, ""
