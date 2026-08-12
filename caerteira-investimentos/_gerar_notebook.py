"""Gerador do notebook calculadora_investimentos.ipynb a partir dos .py existentes."""

import json
import os

AQUI = os.path.dirname(os.path.abspath(__file__))
NOME_SAIDA = os.path.join(AQUI, "calculadora_investimentos.ipynb")

MODULOS = [
    ("statusinvest.py", """## 1. Coleta de dados — `statusinvest.py`

Módulo que busca os dados no **Status Invest** (sem dependências externas):

* **Universo completo** (~100 ativos por categoria, limite do próprio site) via endpoint
  `advancedsearchresult` (mesmo usado pela busca avançada do site, via POST).
* **Página individual** de um ticker (ex.: `/acoes/petr4`): extrai o input oculto
  `#indicator-current` (30 indicadores do dia em JSON), os cards de preço/cota e,
  para FIIs, os blocos de indicadores (P/VP, valor patrimonial da cota).
* **Selic anualizada** via API aberta do Banco Central (`bcdata.sgs.4390`) para comparar
  com renda fixa.
* Cache local em `cache_statusinvest.json` para não rebaixar tudo a cada execução.
"""),
    ("recomendador.py", """## 2. Motor de recomendação — `recomendador.py`

* **3 perfis de risco** (`conservador`, `moderado`, `arrojado`), cada um com pesos
  próprios para: Dividend Yield, P/L, P/VP, ROE, ROIC, margem líquida, endividamento,
  crescimento e liquidez — além de filtros padrão.
* **Filtros personalizados** (liquidez mínima, DY mín./máx., P/L máx., P/VP máx., setor).
* **Score 0–100**: cada métrica é normalizada entre os candidatos (percentis 5–95,
  com clipes para resistir a outliers), invertida quando "menor é melhor" e combinada
  pelos pesos do perfil.
* **Valor justo de Graham** = √(22,5 × LPA × VPA) e margem de segurança.
* **Projeção** do montante (juros compostos) em 3 cenários (conservador/moderado/arrojado)
  usando DY + crescimento, e da renda mensal do 1º ano.
"""),
    ("calculadora.py", """## 3. Interface — `calculadora.py`

Orquestra tudo: carrega (ou baixa) o universo com cache, adiciona tickers avulsos
via scraping de página, aplica filtros, gera o ranking, detalha a melhor opção,
compara com CDI/Selic e exporta CSV. Também funciona como CLI:

```
python calculadora.py --perfil moderado --valor 5000 --prazo 60 --top 10
python calculadora.py --tickers PETR4,VALE3,MXRF11 --perfil conservador --csv ranking.csv
```

> Nas células a seguir o código foi embutido para consulta/depuração.
> A versão "oficial" fica nos arquivos `.py` ao lado.
"""),
]

FIM = """## Observações finais

* **Ferramenta educacional.** Os dados vêm do Status Invest e as projeções usam
  indicadores **passados** (DY e crescimento), que não garantem retornos futuros.
  Isto **não é** uma recomendação de investimento.
* **Limite do site:** o endpoint de busca avançada devolve ~100 ativos por categoria.
  Tickeres fora dessa lista (ex.: `PETR4`) são buscados página a página
  automaticamente — basta incluí-los em `tickers`.
* **Anomalias de dados:** DY de FII acima de 35% é tratado como dado corrompido
  (o próprio Status Invest publica valores absurdos) e é descartado;
  ativos sem preço são excluídos.
* Para rodar a versão CLI: `python calculadora.py --help`.
"""

DEMO1_MD = """## 4. Exemplo completo

Rode a célula abaixo. Ela baixa (ou usa o cache de) ações e FIIs,
aplica o perfil escolhido e apresenta o ranking, a melhor opção,
a projeção e o comparativo com o CDI.

Dica: altere `perfil`, `valor`, `prazo` e `filtros` e execute de novo.
"""

DEMO1 = '''# =====================================================================
# ANÁLISE COMPLETA
# =====================================================================
from types import SimpleNamespace

cfg = {
    "valor": 5000.0,          # quanto quer investir (R$)
    "prazo": 120,             # prazo em meses
    "perfil": "moderado",     # "conservador" | "moderado" | "arrojado"
    "tipos": None,            # None = ações + FIIs | ["acao"] | ["fii"] | ["bdr"]
    "tickers": set(),         # ex.: {"PETR4", "MXRF11"} para comparar ativos específicos
    "filtros": {},            # extras: {"min_dy": 6, "max_pl": 15, "min_liquidez": 1000000}
    "top": 10,
    "csv": None,              # ex.: "ranking.csv" para exportar
    "cli": SimpleNamespace(atualizar=False, offline=False, cache_dias=7),
}

executar(cfg)
'''

DEMO2_MD = """## 5. Comparar apenas ativos escolhidos

Tickeres fora do universo da busca avançada (ex.: `PETR4`, `MXRF11`) são
buscados nas páginas individuais automaticamente.
"""

DEMO2 = '''cfg = {
    **cfg,
    "valor": 3000.0,
    "prazo": 120,
    "perfil": "conservador",
    "tickers": {"PETR4", "VALE3", "MXRF11", "TAEE11"},
    "top": 5,
}
executar(cfg)
'''

INT_MD = """## 6. Modo interrogado (opcional)

Equivalente à versão CLI sem argumentos. Uma caixa de perguntas pode aparecer
em algumas interfaces de notebook; em outras, use as células automatizadas acima.
"""

INT_CODE = """# cfg = coletar_interativo()
# executar(cfg)
"""


def _esta_em_string(linhas, i):
    n = 0
    aberta = None
    for j in range(i):
        l = linhas[j]
        k = 0
        while True:
            idx = l.find(aberta, k) if aberta else min(
                (x for x in [l.find('"""', k), l.find("'''", k)] if x >= 0), default=-1
            )
            if idx < 0:
                break
            if aberta:
                aberta = None
                k = idx + 3
                n += 1
            else:
                aberta = l[idx:idx + 3]
                k = idx + 3
                n += 1
    return aberta is not None


def dividir(fonte):
    linhas = fonte.split("\n")
    celulas = []
    atual = None
    aberta = None
    cabeçalho_da_linha = 0
    for i, linha in enumerate(linhas):
        if aberta is None and (linha.lstrip().startswith('"""') or linha.lstrip().startswith("'''")):
            aberta = linha.lstrip()[:3]
            if linha.count(aberta) >= 2 and linha.rstrip().endswith(aberta):
                aberta = None
            continue
        if aberta is not None:
            if aberta in linha:
                aberta = None
            continue
        if linha.startswith(("def ", "class ")):
            if atual is not None and len("\n".join(atual)) > 2500:
                celulas.append("\n".join(atual))
                atual = None
        if atual is None:
            atual = []
        atual.append(linha)
    if atual is not None:
        celulas.append("\n".join(atual))
    return [c for c in celulas if c.strip()]


def linhas(texto):
    partes = texto.split("\n")
    if partes and partes[-1] == "":
        partes.pop()
    return [p + "\n" for p in partes]


def main():
    celulas = []
    for arquivo, intro in MODULOS:
        celulas.append({"cell_type": "markdown", "metadata": {}, "source": linhas(intro)})
        with open(os.path.join(AQUI, arquivo), encoding="utf-8") as f:
            fonte = f.read()
        if arquivo == "calculadora.py":
            marca = '\nif __name__ == "__main__":'
            corte = fonte.find(marca)
            if corte > 0:
                fonte = fonte[:corte]
        for parte in dividir(fonte):
            celulas.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": linhas(parte)})

    celulas.append({"cell_type": "markdown", "metadata": {}, "source": linhas(DEMO1_MD)})
    celulas.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": linhas(DEMO1)})
    celulas.append({"cell_type": "markdown", "metadata": {}, "source": linhas(DEMO2_MD)})
    celulas.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": linhas(DEMO2)})
    celulas.append({"cell_type": "markdown", "metadata": {}, "source": linhas(INT_MD)})
    celulas.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": linhas(INT_CODE)})
    celulas.append({"cell_type": "markdown", "metadata": {}, "source": linhas(FIM)})

    notebook = {
        "cells": celulas,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.12"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    with open(NOME_SAIDA, "w", encoding="utf-8") as f:
        json.dump(notebook, f, ensure_ascii=False, indent=1)
    print(f"gerado: {NOME_SAIDA} | células: {len(celulas)}")


if __name__ == "__main__":
    main()