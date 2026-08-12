"""Calculadora de Investimentos Personalizada (Status Invest).

Uso:
    python calculadora.py                          # modo interativo guiado
    python calculadora.py --valor 5000 --prazo 120 --perfil moderado
    python calculadora.py --tickers PETR4,VALE3,MXRF11 --top 5 --csv resultado.csv

Os dados fundamentalistas são buscados no Status Invest. Para respostas
mais rápidas, o universo é salvo em cache local (cache_statusinvest.json).
"""

import argparse
import csv
import os
import sys
from datetime import date, datetime
from types import SimpleNamespace

import recomendador
import statusinvest

try:
    AQUI = os.path.dirname(os.path.abspath(__file__))
except NameError:
    AQUI = os.getcwd()
CACHE_PADRAO = os.path.join(AQUI, "cache_statusinvest.json")

ANSI_VERDE = "\033[92m"
ANSI_CINZA = "\033[90m"
ANSI_RESET = "\033[0m"

_cores = True


def _iniciar_cores():
    global _cores
    if os.name == "nt":
        os.system("")


def cor(texto, codigo):
    if not _cores:
        return texto
    return f"{codigo}{texto}{ANSI_RESET}"


def fmt_br(valor, casas=2):
    if valor is None:
        return "-"
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return texto


def fmt_moeda(valor, casas=2):
    if valor is None:
        return "-"
    return "R$ " + fmt_br(valor, casas)


def fmt_pct(valor, casas=2):
    if valor is None:
        return "-"
    return fmt_br(valor, casas) + "%"


def ler_numero(mensagem, padrao=None):
    while True:
        sugestao = f" (padrão: {padrao})" if padrao is not None else ""
        entrada = input(mensagem + sugestao + ": ").strip().replace(",", ".")
        if not entrada and padrao is not None:
            return float(padrao)
        try:
            return float(entrada)
        except ValueError:
            print("Valor inválido. Digite um número.")


def detectar_tipo(ticker):
    t = ticker.upper().strip()
    if t.endswith("11"):
        return "fii"
    if len(t) >= 5 and t[-2:].isdigit():
        return "bdr"
    return "acao"


def coletar_interativo():
    print(cor("=== CALCULADORA DE INVESTIMENTOS (Status Invest) ===", ANSI_VERDE))
    print("Deixe em branco para usar o padrão entre parênteses.\n")

    valor = ler_numero("Quanto você quer investir (R$)", "10000")
    prazo = int(ler_numero("Prazo em meses", "120"))

    print("\nPerfil de risco:")
    for i, nome in enumerate(recomendador.PERFIS, 1):
        print(f"  {i} - {nome} -> {recomendador.PERFIS[nome]['rotulo']}")
    escolha = input("Perfil (1-conservador, 2-moderado, 3-arrojado) [2]: ").strip()
    perfil = {"1": "conservador", "2": "moderado", "3": "arrojado"}.get(escolha, "moderado")

    print("\nTipos de ativos: 1-acões 2-FIIs 3-BDRs 4-todos")
    escolha = input("Tipo (padrão: todos): ").strip()
    tipos = {"1": ["acao"], "2": ["fii"], "3": ["bdr"], "4": None}.get(escolha)
    if tipos is None and escolha != "":
        print("Opção inválida, usando 'todos'.")

    ticker_entrada = input(
        "\nTickers específicos separados por vírgula (vazio = analisar todo o mercado): "
    ).strip()
    tickers = {t.strip().upper() for t in ticker_entrada.split(",")} if ticker_entrada else set()

    filtros = dict(recomendador.PERFIS[perfil]["filtros"])
    extra = input(
        f"\nFiltros extras (vazio = padrões do perfil). Formato: min-dy,max-pl,max-pvp\n"
        f"Padrões atuais: {filtros}\n> "
    ).strip()
    if extra:
        partes = [p.strip() for p in extra.replace(";", ",").split(",")]
        if len(partes) >= 1 and partes[0]:
            filtros["min_dy"] = float(partes[0])
        if len(partes) >= 2 and partes[1]:
            filtros["max_pl"] = float(partes[1])
        if len(partes) >= 3 and partes[2]:
            filtros["max_pvp"] = float(partes[2])
        if len(partes) >= 4 and partes[3]:
            filtros["min_liquidez"] = float(partes[3])

    return {
        "valor": valor,
        "prazo": prazo,
        "perfil": perfil,
        "tipos": tipos,
        "tickers": tickers,
        "filtros": filtros,
        "top": 10,
    }


def montar_argumentos():
    p = argparse.ArgumentParser(
        description="Calculadora de Investimentos Personalizada baseada em dados do Status Invest.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--valor", type=float, default=None, help="valor a investir (R$)")
    p.add_argument("--prazo", type=int, default=None, help="prazo em meses")
    p.add_argument("--perfil", choices=list(recomendador.PERFIS), default=None)
    p.add_argument(
        "--tipo",
        choices=["auto", "acao", "fii", "bdr"],
        default="auto",
        help="categorias consideradas",
    )
    p.add_argument("--tickers", default=None, help="lista separada por vírgula")
    p.add_argument("--min-liquidez", type=float, default=None)
    p.add_argument("--min-dy", type=float, default=None)
    p.add_argument("--max-pl", type=float, default=None)
    p.add_argument("--max-pvp", type=float, default=None)
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--csv", default=None, help="exporta o ranking para um arquivo CSV")
    p.add_argument("--atualizar", action="store_true", help="ignora o cache e baixa de novo")
    p.add_argument("--offline", action="store_true", help="usa apenas o cache salvo")
    p.add_argument("--cache-dias", type=int, default=7, help="idade máxima do cache (dias)")
    p.add_argument("--sem-cores", action="store_true", help="desativa cores no terminal")
    return p.parse_args()


def carregar_universo(args, categorias):
    """Retorna {tipo: [registros]} usando cache quando possível."""
    global CACHE_PADRAO
    cache = {}
    if not args.atualizar:
        try:
            cache = statusinvest.carregar_cache(CACHE_PADRAO)
            salvo = datetime.fromisoformat(cache["salvo_em"])
            dias = (datetime.now() - salvo).total_seconds() / 86400
            if dias > args.cache_dias:
                cache = {}
                print("Cache expirado, baixando dados atualizados...")
        except (FileNotFoundError, KeyError, ValueError):
            cache = {}

    universo = {}
    para_baixar = [t for t in categorias if t not in cache.get("universo", {})]
    if para_baixar and args.offline:
        raise SystemExit(
            "Modo --offline sem cache válido para: " + ", ".join(para_baixar)
        )
    universo.update(cache.get("universo", {}))
    for tipo in para_baixar:
        print(f"Baixando universo de {tipo.upper()}s do Status Invest...")
        universo[tipo] = statusinvest.buscar_universo(tipo)
        if universo[tipo]:
            print(f"  -> {len(universo[tipo])} ativos carregados "
                  "(o Status Invest limita a busca avançada a ~100 por categoria)")
        else:
            print(f"  -> a categoria {tipo} não retornou ativos neste momento")
        statusinvest.salvar_cache(CACHE_PADRAO, universo)
    return universo


def adicionar_tickers_avulsos(universo, tickers):
    """Busca na página individual os tickers solicitados que não estão no universo."""
    for ticker in sorted(tickers):
        presente = any(
            reg["ticker"] == ticker and reg["tipo"] == tipo
            for tipo, lista in universo.items()
            for reg in lista
        )
        if presente:
            continue
        tipo = detectar_tipo(ticker)
        print(f"Ticker {ticker} fora do universo {tipo}, buscando página individual...")
        detalhe = statusinvest.buscar_detalhes_ativo(ticker, tipo)
        universo.setdefault(tipo, []).append(statusinvest.detalhe_para_registro(detalhe))


def identificar_categorias(perfil, tipos, tickers):
    if tickers:
        return sorted({detectar_tipo(t) for t in tickers})
    if tipos:
        return tipos
    return ["acao", "fii"]


def _titulo(texto):
    print("\n" + cor(texto.upper(), ANSI_VERDE))


def _mostrar_tabela(linhas, colunas, larguras, destaque_col=None):
    cab = "  ".join(col.ljust(larguras[i]) for i, col in enumerate(colunas))
    print(cor(cab, ANSI_CINZA))
    for linha in linhas:
        texto = "  ".join(str(linha[i]).ljust(larguras[i]) for i in range(len(colunas)))
        if destaque_col is not None and linha[0] == 1:
            texto = cor(texto, ANSI_VERDE)
        print(texto)


def detalhar_vencedor(vencedor, valor, prazo):
    print()
    print(cor("MELHOR OPÇÃO RECOMENDADA", ANSI_VERDE))
    print(f"  {vencedor['ticker']} - {vencedor['nome']} ({vencedor['tipo'].upper()})")
    print(f"  Preço atual ................ {fmt_moeda(vencedor.get('preco'))}")
    print(f"  Dividend Yield ............. {fmt_pct(vencedor.get('dy'))}")
    print(f"  P/L ........................ {fmt_br(vencedor.get('pl'))}")
    print(f"  P/VP ....................... {fmt_br(vencedor.get('pvp'))}")
    print(f"  ROE ........................ {fmt_pct(vencedor.get('roe'))}")
    if vencedor.get("roic") is not None:
        print(f"  ROIC ....................... {fmt_pct(vencedor.get('roic'))}")
    print(f"  Margem líquida ............. {fmt_pct(vencedor.get('margem_liquida'))}")
    if vencedor.get("endividamento") is not None:
        print(f"  Dív. líquida/PL ............ {fmt_br(vencedor.get('endividamento'))}")
    print(f"  Crescimento (base) ......... {fmt_pct(recomendador.cres_ativo(vencedor))}")
    print(f"  Liquidez média diária ...... {fmt_moeda(vencedor.get('liquidez'), 0)}")
    if vencedor.get("lpa") is not None and vencedor.get("vpa") is not None:
        print(f"  LPA ......................... {fmt_moeda(vencedor.get('lpa'))}")
        print(f"  VPA ......................... {fmt_moeda(vencedor.get('vpa'))}")

    graham = vencedor.get("_graham")
    if graham:
        margem = (graham / vencedor["preco"] - 1.0) * 100.0
        print(f"  Valor justo (Graham) ....... {fmt_moeda(graham)}")
        print(
            f"  Margem de segurança ........ {fmt_pct(margem)}"
            + ("  (desconto em relação ao justo)" if margem > 0 else "  (acima do justo)")
        )

    _titulo(f"Projeção para {fmt_moeda(valor, 0)} em {prazo} meses")
    projecoes = recomendador.projetar(vencedor, valor, prazo)
    linhas = []
    larguras = [13, 15, 20, 22]
    for proj in projecoes:
        linhas.append(
            [
                proj["cenario"],
                fmt_pct(proj["retorno_anual"]),
                fmt_moeda(proj["montante"]),
                fmt_moeda(proj["renda_mensal"]),
            ]
        )
    _mostrar_tabela(
        linhas,
        ["Cenário", "Retorno a.a.", "Montante final", "Renda mensal (1º ano)"],
        larguras,
    )
    return projecoes


def comparar_renda_fixa(montante_projetado, valor, prazo, selic):
    _titulo("Comparativo com renda fixa (CDI/Selic)")
    if selic is None:
        print("  Selic não disponível no momento; número de referência: 10,5% a.a.")
        selic = 0.105
    anos = prazo / 12.0
    montante_cdi = valor * ((1.0 + selic) ** anos)
    print(f"  Selic anualizada (BCB): {fmt_pct(selic * 100)}")
    print(f"  Montante se estivesse em renda fixa (CDI): {fmt_moeda(montante_cdi)}")
    if montante_projetado:
        dif = (montante_projetado / montante_cdi - 1.0) * 100.0
        if dif >= 0:
            print(f"  O melhor ativo projeta {fmt_pct(dif)} a MAIS que o CDI no prazo.")
        else:
            print(f"  Atenção: o melhor ativo projeta {fmt_pct(-dif)} a MENOS que o CDI.")


def exportar_csv(caminho, ordenados):
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        escrever = csv.writer(f, delimiter=";")
        escrever.writerow(
            ["posicao", "ticker", "nome", "tipo", "preco", "score", "dy", "pl", "pvp",
             "roe", "roic", "margem_liquida", "endividamento", "crescimento",
             "liquidez_diaria", "valor_justo_graham"]
        )
        for pos, r in enumerate(ordenados, 1):
            escrever.writerow(
                [
                    pos, r["ticker"], r["nome"], r["tipo"], r.get("preco"),
                    round(r["_score"], 2), r.get("dy"), r.get("pl"), r.get("pvp"),
                    r.get("roe"), r.get("roic"), r.get("margem_liquida"),
                    r.get("endividamento"), recomendador.cres_ativo(r),
                    r.get("liquidez"), round(r["_graham"], 2) if r.get("_graham") else None,
                ]
            )
    print(f"\nRanking exportado para {caminho}")


def executar(cfg):
    valor = cfg["valor"]
    prazo = cfg["prazo"]
    perfil = cfg["perfil"]
    cli = cfg.get("cli", SimpleNamespace(atualizar=False, offline=False, cache_dias=7))
    categorias = identificar_categorias(perfil, cfg["tipos"], cfg["tickers"])

    universo = carregar_universo(cli, categorias)
    if cfg["tickers"]:
        adicionar_tickers_avulsos(universo, cfg["tickers"])

    todos = [reg for tipo in categorias for reg in universo.get(tipo, [])]
    filtros = dict(recomendador.PERFIS[perfil]["filtros"])
    filtros.update(cfg["filtros"] or {})
    filtros["tickers"] = cfg["tickers"]

    candidatos = recomendador.aplicar_filtros(todos, filtros)
    if not candidatos:
        print("Nenhum ativo passou nos filtros. Afrouxe os critérios e tente de novo.")
        return

    _titulo(f"Análise: {len(candidatos)} ativos elegíveis")
    print(
        f"  Valor: {fmt_moeda(valor, 0)} | Prazo: {prazo} meses | "
        f"Perfil: {perfil}"
    )

    ordenados = recomendador.ranking(candidatos, perfil, top=cfg["top"])
    if not ordenados:
        print("Nenhum ativo conseguiu ser pontuado (dados insuficientes).")
        return

    deste_dia = date.today().isoformat()
    linhas = []
    for pos, r in enumerate(ordenados, 1):
        linhas.append(
            [
                pos,
                r["ticker"],
                (r["nome"] or "")[:26],
                fmt_moeda(r.get("preco")),
                fmt_br(r["_score"], 1),
                fmt_pct(r.get("dy")),
                fmt_br(r.get("pl")),
                fmt_br(r.get("pvp")),
                fmt_pct(recomendador.cres_ativo(r)),
            ]
        )
    _mostrar_tabela(
        linhas,
        ["#", "TICKER", "NOME", "PREÇO", "SCORE", "DY", "P/L", "P/VP", "CRESC"],
        [2, 8, 27, 12, 6, 8, 7, 7, 8],
        destaque_col=0,
    )
    print(cor(f"  Dados do Status Invest em {deste_dia}. Score 0-100 conforme o perfil {perfil}.", ANSI_CINZA))

    vencedor = ordenados[0]
    projecoes = detalhar_vencedor(vencedor, valor, prazo)

    selic = statusinvest.buscar_selic_anual()
    montante_medio = projecoes[1]["montante"] if len(projecoes) > 1 else projecoes[0]["montante"]
    comparar_renda_fixa(montante_medio, valor, prazo, selic)

    if cfg.get("csv"):
        exportar_csv(cfg["csv"], ordenados)

    print()
    print(
        cor(
            "Aviso: ferramenta educacional. Os dados vêm do Status Invest e as "
            "projeções usam indicadores passados (DY e crescimento), que não "
            "garantem retornos futuros. Não é uma recomendação de investimento.",
            ANSI_CINZA,
        )
    )


def main():
    global CACHE_PADRAO, _cores
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    args = montar_argumentos()
    _cores = not args.sem_cores
    if _cores:
        _iniciar_cores()

    interativo = all(
        x is None for x in (args.valor, args.prazo, args.perfil, args.tickers)
    )
    if interativo:
        cfg = coletar_interativo()
    else:
        perfil = args.perfil or "moderado"
        cfg = {
            "valor": args.valor if args.valor is not None else 10000.0,
            "prazo": args.prazo if args.prazo is not None else 120,
            "perfil": perfil,
            "tipos": None if args.tipo == "auto" else [args.tipo],
            "tickers": {t.upper().strip() for t in args.tickers.split(",")} if args.tickers else set(),
            "filtros": {
                k: v for k, v in {
                    "min_dy": args.min_dy,
                    "max_pl": args.max_pl,
                    "max_pvp": args.max_pvp,
                    "min_liquidez": args.min_liquidez,
                }.items() if v is not None
            },
            "top": args.top,
            "csv": args.csv,
            "cli": args,
        }
    try:
        executar(cfg)
    except statusinvest.ErroStatusInvest as erro:
        print(f"Erro: {erro}")
        raise SystemExit(1) from erro
    except KeyboardInterrupt:
        print("\nOperação cancelada.")
        sys.exit(130)


if __name__ == "__main__":
    main()