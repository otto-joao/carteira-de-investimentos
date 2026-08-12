"""Coleta de dados do Status Invest (https://statusinvest.com.br).

Sem dependências externas (apenas a biblioteca padrão do Python).

Duas estratégias de coleta:

1. Universo completo (todas as ações/FIIs/BDRs de uma vez) via endpoint
   /category/advancedsearchresult -- o mesmo que o site usa na "busca avançada".
2. Página individual do ativo (ex.: https://statusinvest.com.br/acoes/petr4):
   o input oculto #indicator-current contém os 30 indicadores do dia em JSON.

Atribuição de créditos: os indicadores pertencem ao Status Invest e são usados
aqui somente para fins educacionais. Use com moderação e respeite o site.
"""

import html as _html
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, date

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Referer": "https://statusinvest.com.br/",
    "X-Requested-With": "XMLHttpRequest",
}

CATEGORIAS = {"acao": 1, "fii": 2, "bdr": 3}
CAMINHOS = {
    "acao": "acoes",
    "fii": "fundos-imobiliarios",
    "bdr": "bdr",
}

FILTRO_PADRAO = {
    "Sector": "",
    "SubSector": "",
    "Segment": "",
    "my_range": "0;25",
    "dy": {"Item1": None, "Item2": None},
    "p_L": {"Item1": None, "Item2": None},
    "p_VP": {"Item1": None, "Item2": None},
    "p_Ativo": {"Item1": None, "Item2": None},
    "margemBruta": {"Item1": None, "Item2": None},
    "margemEbit": {"Item1": None, "Item2": None},
    "margemLiquida": {"Item1": None, "Item2": None},
    "p_Ebit": {"Item1": None, "Item2": None},
    "eV_Ebit": {"Item1": None, "Item2": None},
    "dividaLiquidaEbit": {"Item1": None, "Item2": None},
    "dividaliquidaPatrimonioLiquido": {"Item1": None, "Item2": None},
    "p_SR": {"Item1": None, "Item2": None},
    "p_CapitalGiro": {"Item1": None, "Item2": None},
    "p_AtivoCirculante": {"Item1": None, "Item2": None},
    "roe": {"Item1": None, "Item2": None},
    "roic": {"Item1": None, "Item2": None},
    "roa": {"Item1": None, "Item2": None},
    "liquidezCorrente": {"Item1": None, "Item2": None},
    "pl_Ativo": {"Item1": None, "Item2": None},
    "passivo_Ativo": {"Item1": None, "Item2": None},
    "giroAtivos": {"Item1": None, "Item2": None},
    "receitas_Cagr5": {"Item1": None, "Item2": None},
    "lucros_Cagr5": {"Item1": None, "Item2": None},
    "liquidezMediaDiaria": {"Item1": None, "Item2": None},
    "vpa": {"Item1": None, "Item2": None},
    "lpa": {"Item1": None, "Item2": None},
    "valorMercado": {"Item1": None, "Item2": None},
}

TEMPO_ENTRE_REQUISICOES = 0.8
TIMEOUT = 30

_CANONICO_NUM = {
    "preco": ("price",),
    "dy": ("dy",),
    "pl": ("p_l",),
    "pvp": ("p_vp",),
    "roe": ("roe",),
    "roic": ("roic",),
    "margem_liquida": ("margemliquida",),
    "endividamento": ("dividaliquidapatrimonioliquido",),
    "cresc_receitas": ("receitas_cagr5",),
    "cresc_lucros": ("lucros_cagr5",),
    "cresc_dividendos": ("dividend_cagr",),
    "cresc_cota": ("cota_cagr",),
    "liquidez": ("liquidezmediadiaria",),
    "vpa": ("vpa",),
    "lpa": ("lpa",),
    "valormercado": ("valormercado",),
    "valor_patrim_cota": ("valorpatrimonialcota",),
}

_CANONICO_TXT = {
    "ticker": ("ticker",),
    "nome": ("companyname",),
    "setor": ("sectorname",),
    "segmento": ("segmentname", "segment"),
}


class ErroStatusInvest(Exception):
    pass


def _num(valor):
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).strip()
    texto = re.sub(r"<[^>]+>", "", texto)
    texto = texto.replace("R$", "").replace("%", "").strip()
    if texto in ("", "-", "--", "n/d", "N/D"):
        return None
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        try:
            return float(texto)
        except ValueError:
            return None


def _pedir(url):
    return _tentar(
        lambda: urllib.request.urlopen(
            urllib.request.Request(url, headers=HEADERS), timeout=TIMEOUT
        ).read().decode("utf-8", errors="replace"),
        url,
    )


def _postar(url, corpo):
    def fazer():
        req = urllib.request.Request(url, data=corpo.encode(), headers=HEADERS, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        return urllib.request.urlopen(req, timeout=TIMEOUT).read().decode("utf-8", errors="replace")

    return _tentar(fazer, url)


def _tentar(fazer, url):
    for tentativa in range(2):
        try:
            return fazer()
        except Exception as erro:
            if tentativa == 1:
                raise ErroStatusInvest(
                    f"Falha ao acessar {url}: {erro}. "
                    "Confira sua conexão e tente novamente."
                ) from erro
            time.sleep(2)
    return None


def _espera():
    time.sleep(TEMPO_ENTRE_REQUISICOES)


def _pegar_valor(registro, nomes):
    for nome in nomes:
        if nome in registro and registro[nome] not in (None, "", "-", "--"):
            return _num(registro[nome])
    return None


def _pegar_texto(registro, nomes):
    for nome in nomes:
        if nome in registro and registro[nome] not in (None, "", "-", "--"):
            return str(registro[nome]).strip()
    return None


def _normalizar(linha, tipo):
    bruto = {str(k).lower(): v for k, v in linha.items()}
    reg = {"tipo": tipo, "fonte": "universo"}
    for chave, nomes in _CANONICO_NUM.items():
        reg[chave] = _pegar_valor(bruto, nomes)
    for chave, nomes in _CANONICO_TXT.items():
        reg[chave] = _pegar_texto(bruto, nomes)
    if tipo == "fii" and reg.get("dy") is not None and reg["dy"] > 35:
        reg["dy"] = None
    return reg


def _valida_universo(dados, tipo):
    if not isinstance(dados, list) or not dados:
        if tipo == "bdr":
            return
        raise ErroStatusInvest(
            f"Nenhum ativo retornado para a categoria '{tipo}'. "
            "O Status Invest pode ter mudado o endpoint ou bloqueado a "
            "requisição. Tente novamente em alguns minutos."
        )


def buscar_universo(tipo="acao"):
    """Retorna a lista de ativos da categoria ('acao', 'fii' ou 'bdr').

    O Status Invest limita a busca avançada a ~100 ativos por categoria.
    Use buscar_detalhes_ativo para tickers específicos fora dessa lista.
    """
    tipo = tipo.lower()
    if tipo not in CATEGORIAS:
        raise ErroStatusInvest(f"Categoria inválida: '{tipo}' (use acao, fii ou bdr).")
    busca = urllib.parse.urlencode(
        {"search": json.dumps(FILTRO_PADRAO, ensure_ascii=False), "CategoryType": CATEGORIAS[tipo]}
    )
    url = "https://statusinvest.com.br/category/advancedsearchresult"
    corpo = _postar(url, busca)
    if corpo is None:
        corpo = _pedir(url + "?" + busca)
    _espera()
    if corpo is None:
        raise ErroStatusInvest("Status Invest não respondeu. Tente novamente em instantes.")
    try:
        dados = json.loads(corpo)
    except json.JSONDecodeError as erro:
        raise ErroStatusInvest(
            "Resposta inesperada do Status Invest (não era JSON). O site pode ter "
            "alterado a estrutura. "
        ) from erro
    _valida_universo(dados, tipo)
    return [_normalizar(linha, tipo) for linha in dados]


def _conteudo_input(html_texto, input_id):
    padrao = re.compile(
        r'<input[^>]*id="' + re.escape(input_id) + r'"[^>]*value="([\s\S]*?)"\s*/?>'
    )
    m = padrao.search(html_texto)
    if not m:
        return None
    try:
        return json.loads(_html.unescape(m.group(1)))
    except json.JSONDecodeError:
        return None


def _cards_top_info(html_texto):
    padrao = re.compile(
        r'<div title="([^"]+)"[\s\S]*?<strong class="value">([\s\S]*?)</strong>'
    )
    cards = {}
    for titulo, valor in padrao.findall(html_texto):
        cards.setdefault(titulo, _html.unescape(valor).strip())
    return cards


def _blocos_info(html_texto):
    padrao = re.compile(
        r'<div class="info[^"]*">[\s\S]*?<h3 class="title[^>]*>([^<]+)</h3>'
        r'[\s\S]*?<strong class="value">([\s\S]*?)</strong>'
    )
    blocos = {}
    for titulo, valor in padrao.findall(html_texto):
        blocos.setdefault(_html.unescape(titulo).strip(), _html.unescape(valor).strip())
    return blocos


def buscar_detalhes_ativo(ticker, tipo="acao"):
    """Busca a página do ativo e extrai preço, nome e os 30 indicadores do dia."""
    ticker = ticker.upper().strip()
    tipo = tipo.lower()
    if tipo not in CATEGORIAS:
        raise ErroStatusInvest(f"Categoria inválida: '{tipo}'.")
    url = f"https://statusinvest.com.br/{CAMINHOS[tipo]}/{ticker.lower()}"
    corpo = _pedir(url)
    _espera()

    indicadores = _conteudo_input(corpo, "indicator-current")
    card = _cards_top_info(corpo)
    nome = None
    m_nome = re.search(r'data-code="[A-Z0-9]+"\s+data-name="([^"]+)"', corpo)
    if m_nome:
        nome = _html.unescape(m_nome.group(1))
    if nome is None:
        m_h1 = re.search(r'<h1[^>]*title="([^"]+)"', corpo)
        if m_h1:
            nome = _html.unescape(m_h1.group(1))

    ind = {}
    if isinstance(indicadores, list):
        for item in indicadores:
            if isinstance(item, dict) and item.get("Key"):
                valor = item.get("Value")
                ind[str(item["Key"]).lower()] = _num(valor)
    else:
        blocos = _blocos_info(corpo)
        ind["p_vp"] = _num(blocos.get("P/VP"))
        ind["vpa"] = _num(
            blocos.get("Valor patrimonial da cota (VPC)")
            or blocos.get("Val. patrimonial p/cota")
            or blocos.get("Valor patrimonial p/cota")
        )
        ind["patrimonio"] = _num(blocos.get("Patrimônio"))

    def v(indice):
        return _pegar_valor(ind, (indice,))

    dy = v("dy")
    if dy is None:
        dy = _num(card.get("Dividend Yield com base nos últimos 12 meses"))

    return {
        "ticker": ticker,
        "nome": nome if nome else ticker,
        "tipo": tipo,
        "fonte": "pagina",
        "preco": _num(card.get("Valor atual do ativo")),
        "variacao_dia": card.get("Variação do valor do ativo com base no dia anterior"),
        "dy": dy,
        "liquidez": _num(card.get("Liquidez média diária")),
        "min_52s": _num(card.get("Min. 52 semanas") or card.get("Valor mínimo das últimas 52 semanas")),
        "max_52s": _num(card.get("Máx. 52 semanas") or card.get("Valor máximo das últimas 52 semanas")),
        "valorizacao_12m": card.get("Valorização (12m)") or card.get("Valorização no preço do ativo com base nos últimos 12 meses"),
        "indicadores": ind,
    }


def detalhe_para_registro(detalhe):
    """Converte o resultado de buscar_detalhes_ativo no mesmo formato do universo."""
    ind = detalhe["indicadores"]

    def v(*nomes):
        return _pegar_valor(ind, nomes)

    reg = {
        "ticker": detalhe["ticker"],
        "nome": detalhe["nome"],
        "tipo": detalhe["tipo"],
        "fonte": "pagina",
        "preco": detalhe["preco"],
        "dy": detalhe["dy"],
        "pl": v("p_l"),
        "pvp": v("p_vp"),
        "roe": v("roe"),
        "roic": v("roic"),
        "margem_liquida": v("margemliquida"),
        "endividamento": v("dividaliquida_patrimonioliquido"),
        "cresc_receitas": v("receitas_cagr5"),
        "cresc_lucros": v("lucros_cagr5"),
        "cresc_dividendos": None,
        "cresc_cota": None,
        "liquidez": detalhe.get("liquidez"),
        "vpa": v("vpa"),
        "lpa": v("lpa"),
        "valormercado": None,
        "setor": None,
        "segmento": None,
        "valor_patrim_cota": None,
    }
    return reg


def buscar_selic_anual():
    """Taxa Selic anualizada (para comparar com renda fixa), via API do BCB."""
    try:
        url = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.4390/dados/ultimos/10?formato=json"
        corpo = _pedir(url)
        _espera()
        valores = [float(item.get("valor", "0").replace(",", ".")) for item in json.loads(corpo)]
        if not valores:
            return None
        mensal = sum(valores) / len(valores) / 100.0
        anual = (1.0 + mensal) ** 12 - 1.0
        if 0.02 <= anual <= 0.25:
            return anual
    except Exception:
        pass
    return None


def salvar_cache(cache_path, universo_por_tipo):
    dados = {
        "salvo_em": datetime.now().isoformat(timespec="seconds"),
        "salvo_em_data": date.today().isoformat(),
        "universo": universo_por_tipo,
    }
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)


def carregar_cache(cache_path):
    with open(cache_path, "r", encoding="utf-8") as f:
        return json.load(f)