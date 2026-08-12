"""Motor de recomendação: filtros, pontuação e projeção de investimentos."""

import math

MAIOR = 1
MENOR = -1

METRICAS = {
    "dy": MAIOR,
    "pl": MENOR,
    "pvp": MENOR,
    "roe": MAIOR,
    "roic": MAIOR,
    "margem_liquida": MAIOR,
    "endividamento": MENOR,
    "cresc": MAIOR,
    "liquidez": MAIOR,
}

LIMITES = {
    "dy": (0.0, 25.0),
    "pl": (0.0, 60.0),
    "pvp": (0.0, 6.0),
    "roe": (0.0, 40.0),
    "roic": (0.0, 30.0),
    "margem_liquida": (0.0, 40.0),
    "endividamento": (0.0, 4.0),
    "cresc": (-10.0, 30.0),
    "liquidez": None,
}

PERFIS = {
    "conservador": {
        "rotulo": "Conservador (prioriza dividendos e liquidez)",
        "pesos": {
            "dy": 0.30, "pl": 0.08, "pvp": 0.08, "roe": 0.10, "roic": 0.05,
            "margem_liquida": 0.05, "endividamento": 0.14, "liquidez": 0.12,
            "cresc": 0.08,
        },
        "filtros": {"min_liquidez": 1000000.0, "min_dy": 4.0, "max_pl": 18.0, "max_pvp": 3.0},
    },
    "moderado": {
        "rotulo": "Moderado (equilíbrio entre valor e crescimento)",
        "pesos": {
            "dy": 0.20, "pl": 0.12, "pvp": 0.12, "roe": 0.15, "roic": 0.08,
            "margem_liquida": 0.05, "endividamento": 0.10, "liquidez": 0.10,
            "cresc": 0.08,
        },
        "filtros": {"min_liquidez": 500000.0, "max_pl": 25.0, "max_pvp": 5.0},
    },
    "arrojado": {
        "rotulo": "Arrojado (prioriza crescimento e rentabilidade)",
        "pesos": {
            "dy": 0.08, "pl": 0.15, "pvp": 0.12, "roe": 0.20, "roic": 0.12,
            "margem_liquida": 0.05, "endividamento": 0.08, "liquidez": 0.05,
            "cresc": 0.15,
        },
        "filtros": {"min_liquidez": 200000.0, "max_pl": 40.0},
    },
}

_ROTULOS = {
    "dy": "DY",
    "pl": "P/L",
    "pvp": "P/VP",
    "roe": "ROE",
    "roic": "ROIC",
    "margem_liquida": "Marg. líquida",
    "endividamento": "Dív. liq./PL",
    "cresc": "Crescimento",
    "liquidez": "Liquidez diária",
}

_CLIP_DY_PROJECAO = 20.0
_CLIP_CRESC_PROJECAO = (0.0, 12.0)


def _clip(metrica, valor):
    limites = LIMITES.get(metrica)
    if limites is None or valor is None:
        return valor
    return min(max(valor, limites[0]), limites[1])


def cres_ativo(reg):
    """Taxa de crescimento usada na pontuação/projeção, conforme o tipo do ativo."""
    if reg.get("tipo") == "fii":
        v = reg.get("cresc_dividendos")
    else:
        v = reg.get("cresc_lucros")
    if v is None:
        v = reg.get("cresc_receitas")
    return v


def _percentil(valores, p):
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    indice = int(round(p / 100.0 * (len(ordenados) - 1)))
    return ordenados[indice]


def aplicar_filtros(universo, criterios):
    """Aplica os filtros do usuário e retorna os ativos elegíveis."""
    tickers = {t.upper().strip() for t in criterios.get("tickers", set()) if t.strip()}
    tipos = criterios.get("tipos")  # None = todos; senão, lista de tipos
    saida = []
    for reg in universo:
        if tipos and reg.get("tipo") not in tipos:
            continue
        if tickers and reg.get("ticker") not in tickers:
            continue
        if not criterios.get("permitir_sem_preco") and (reg.get("preco") or 0) <= 0:
            continue
        if criterios.get("min_liquidez") and reg.get("liquidez") is not None \
                and reg["liquidez"] < criterios["min_liquidez"]:
            continue
        if criterios.get("min_dy") and reg.get("dy") is not None \
                and reg["dy"] < criterios["min_dy"]:
            continue
        if criterios.get("max_dy") and reg.get("dy") is not None \
                and reg["dy"] > criterios["max_dy"]:
            continue
        if criterios.get("max_pl") and reg.get("pl") is not None \
                and reg["pl"] > criterios["max_pl"]:
            continue
        if criterios.get("max_pvp") and reg.get("pvp") is not None \
                and reg["pvp"] > criterios["max_pvp"]:
            continue
        if criterios.get("min_roe") and reg.get("roe") is not None \
                and reg["roe"] < criterios["min_roe"]:
            continue
        setores = criterios.get("setores")
        if setores and reg.get("setor") not in setores:
            continue
        saida.append(reg)
    return saida


def _valor_metrica(reg, metrica):
    if metrica == "liquidez":
        v = reg.get("liquidez")
        return math.log10(v) if v and v > 0 else None
    if metrica == "cresc":
        return cres_ativo(reg)
    if metrica == "dy":
        v = reg.get("dy")
        if v is None:
            return None
        if v <= 0:
            return v
        if reg.get("tipo") == "fii" and v > 35:
            return None
        return v
    return reg.get(metrica)


def calcular_scores(candidatos, pesos):
    """Normaliza cada métrica entre os candidatos (p5-p95) e calcula nota 0-100."""
    notas = {}
    norm = {}
    for metrica in METRICAS:
        valores = [_clip(metrica, _valor_metrica(r, metrica)) for r in candidatos]
        valores = [v for v in valores if v is not None]
        baixo, alto = _percentil(valores, 5), _percentil(valores, 95)
        norm[metrica] = (baixo, alto)

    for reg in candidatos:
        soma_pesos = 0.0
        soma_notas = 0.0
        detalhes = []
        for metrica, direcao in METRICAS.items():
            peso = pesos.get(metrica, 0.0)
            if not peso:
                continue
            bruto = _valor_metrica(reg, metrica)
            if bruto is None:
                continue
            valor = _clip(metrica, bruto)
            baixo, alto = norm[metrica]
            if alto == baixo:
                nota = 0.5
            else:
                nota = (valor - baixo) / (alto - baixo)
                nota = min(max(nota, 0.0), 1.0)
                if direcao == MENOR:
                    nota = 1.0 - nota
            if metrica == "dy" and (reg.get("dy") or 0) <= 0:
                nota = 0.35
            if metrica == "endividamento" and reg.get("endividamento") is not None and reg["endividamento"] < 0:
                nota = 1.0
            soma_pesos += peso
            soma_notas += nota * peso
            detalhes.append((metrica, nota))
        if soma_pesos > 0:
            notas[reg.get("ticker")] = (soma_notas / soma_pesos) * 100.0
            # assinatura para depuração
            reg["_notas"] = dict(detalhes)
    return notas


def valor_justo_graham(reg):
    """Valor intrínseco de Benjamin Graham: raiz(22,5 x LPA x VPA)."""
    lpa, vpa = reg.get("lpa"), reg.get("vpa")
    if lpa and vpa and lpa > 0 and vpa > 0:
        return math.sqrt(22.5 * lpa * vpa)
    return None


def projetar(reg, valor, meses):
    """Projeta montante ao final do prazo e renda mensal (1º ano), em 3 cenários."""
    dy = min(reg.get("dy") or 0.0, _CLIP_DY_PROJECAO) / 100.0
    base = cres_ativo(reg)
    if base is None:
        base = 0.0
    base = min(max(base, _CLIP_CRESC_PROJECAO[0]), _CLIP_CRESC_PROJECAO[1]) / 100.0
    anos = meses / 12.0
    renda_mensal = valor * (dy / 12.0)
    cenarios = {
        "Conservador": {"g": 0.0},
        "Moderado": {"g": base * 0.5},
        "Arrojado": {"g": base},
    }
    saida = []
    for nome, cfg in cenarios.items():
        r_anual = dy + cfg["g"]
        montante = valor * ((1.0 + r_anual) ** anos)
        saida.append(
            {
                "cenario": nome,
                "retorno_anual": r_anual * 100.0,
                "montante": montante,
                "renda_mensal": renda_mensal,
            }
        )
    return saida


def ranking(candidatos, perfil, top=None):
    """Filtra pela liquidez mínima padrão, pontua e ordena. Retorna lista ordenada."""
    pesos = PERFIS[perfil]["pesos"]
    notas = calcular_scores(candidatos, pesos)
    ordenados = []
    for reg in candidatos:
        nota = notas.get(reg.get("ticker"))
        if nota is None:
            continue
        reg["_score"] = nota
        reg["_graham"] = valor_justo_graham(reg)
        ordenados.append(reg)
    ordenados.sort(key=lambda r: r["_score"], reverse=True)
    if top:
        return ordenados[:top]
    return ordenados