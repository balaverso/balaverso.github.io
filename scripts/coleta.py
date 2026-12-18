"""
Coleta, normaliza e valida os dados do Monitor de Mercado.
Gera dados/mercado.json, lido pela página inicial.

Roda no GitHub Actions (.github/workflows/coleta.yml). Cada fonte é tratada
de forma independente: se uma falhar, o registro fica como "Não confirmado"
com a mensagem de erro, e as demais continuam.

Status:
  C = Confirmado
  R = Confirmado com ressalva (dado defasado, de fonte secundária ou parcial)
  N = Não confirmado (ausente, inválido ou com erro de coleta)
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import traceback
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests

BRT = ZoneInfo("America/Sao_Paulo")
AGORA = datetime.now(BRT)
UA = {"User-Agent": "Mozilla/5.0 (Monitor de Mercado educacional; +https://balajhones.github.io/)"}
SAIDA = os.path.join(os.path.dirname(__file__), "..", "dados", "mercado.json")
ERROS: list[str] = []

ATIVOS = [
    # id, ticker exibido, ticker Yahoo, nome, classe
    ("ibov", "IBOV", "^BVSP", "Ibovespa", "Índices"),
    ("usd", "USD/BRL", "BRL=X", "Dólar comercial", "Câmbio"),
    ("petr4", "PETR4", "PETR4.SA", "Petrobras PN", "Ações"),
    ("vale3", "VALE3", "VALE3.SA", "Vale ON", "Ações"),
    ("itub4", "ITUB4", "ITUB4.SA", "Itaú Unibanco PN", "Ações"),
    ("wege3", "WEGE3", "WEGE3.SA", "WEG ON", "Ações"),
    ("alos3", "ALOS3", "ALOS3.SA", "Allos ON", "Ações"),
    ("alup11", "ALUP11", "ALUP11.SA", "Alupar Units", "Ações"),
    ("egie3", "EGIE3", "EGIE3.SA", "Engie Brasil ON", "Ações"),
    ("bbas3", "BBAS3", "BBAS3.SA", "Banco do Brasil ON", "Ações"),
    ("bova11", "BOVA11", "BOVA11.SA", "iShares Ibovespa", "ETFs"),
    ("ivvb11", "IVVB11", "IVVB11.SA", "iShares S&P 500 (em reais)", "ETFs"),
    ("bthf11", "BTHF11", "BTHF11.SA", "BTHF11", "FIIs"),
    ("cpts11", "CPTS11", "CPTS11.SA", "Capitânia Securities II", "FIIs"),
    ("ggrc11", "GGRC11", "GGRC11.SA", "Zagros Renda Imobiliária", "FIIs"),
    ("mxrf11", "MXRF11", "MXRF11.SA", "Maxi Renda", "FIIs"),
    ("rbva11", "RBVA11", "RBVA11.SA", "Rio Bravo Renda Varejo", "FIIs"),
    ("vgir11", "VGIR11", "VGIR11.SA", "Valora CRI CDI", "FIIs"),
]


def log(msg: str) -> None:
    print(msg, flush=True)


def erro(ctx: str, e: Exception) -> str:
    m = f"{ctx}: {type(e).__name__}: {e}"
    ERROS.append(m)
    log("ERRO " + m)
    return m


def num(x, casas=4):
    try:
        if x is None:
            return None
        f = float(x)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, casas)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- calendário B3
def calendario_b3(anos: list[int]) -> dict[str, str]:
    """Feriados da B3 (calendário BVMF do pacote holidays)."""
    try:
        import holidays

        cal = holidays.financial_holidays("BVMF", years=anos)
        return {d.isoformat(): nome for d, nome in sorted(cal.items())}
    except Exception as e:  # noqa: BLE001
        erro("calendário B3", e)
        return {}


def sessao_valida(d: date, feriados: dict[str, str]) -> bool:
    return d.weekday() < 5 and d.isoformat() not in feriados


def situacao_mercado(feriados: dict[str, str]) -> dict:
    hoje = AGORA.date()
    minutos = AGORA.hour * 60 + AGORA.minute
    if hoje.weekday() >= 5:
        s = "fechado (fim de semana)"
    elif hoje.isoformat() in feriados:
        s = f"fechado (feriado: {feriados[hoje.isoformat()]})"
    elif 10 * 60 <= minutos < 17 * 60 + 55:
        s = "aberto"
    elif minutos < 10 * 60:
        s = "pré-abertura"
    else:
        s = "fechado (após o pregão)"
    d = hoje if (sessao_valida(hoje, feriados) and minutos >= 10 * 60) else hoje - timedelta(days=1)
    while not sessao_valida(d, feriados):
        d -= timedelta(days=1)
    return {"situacao": s, "ultima_sessao_valida": d.isoformat()}


# ---------------------------------------------------------------- ativos (Yahoo)
def coletar_ativo(aid, cod, yticker, nome, classe):
    reg = {
        "id": aid, "cod": cod, "nome": nome, "classe": classe,
        "fonte": "Yahoo Finance (yfinance)",
        "link": f"https://finance.yahoo.com/quote/{yticker}",
        "status": "N", "nota": "", "serie": [],
    }
    try:
        import yfinance as yf

        t = yf.Ticker(yticker)
        h = t.history(period="1y", interval="1d", auto_adjust=False, actions=True)
        if h is None or h.empty or "Close" not in h:
            reg["nota"] = "Ticker não encontrado ou sem negociação no último ano. Código não substituído."
            return reg
        h = h.dropna(subset=["Close"])
        h.index = pd.to_datetime(h.index).tz_localize(None) if h.index.tz is not None else pd.to_datetime(h.index)
        h = h[~h.index.duplicated(keep="last")]
        if len(h) < 2:
            reg["nota"] = "Menos de duas sessões no histórico; variação não calculável."
            return reg

        ult, ant = h.iloc[-1], h.iloc[-2]
        d_ult = h.index[-1].date()
        reg.update({
            "preco": num(ult["Close"]),
            "fech_anterior": num(ant["Close"]),
            "data_anterior": h.index[-2].date().isoformat(),
            "var_pct": num((ult["Close"] / ant["Close"] - 1) * 100, 2),
            "data_ref": d_ult.isoformat(),
            "abertura": num(ult.get("Open")),
            "maxima": num(ult.get("High")),
            "minima": num(ult.get("Low")),
            "volume": num(ult.get("Volume"), 0) if cod not in ("USD/BRL",) else None,
            "min52": num(h["Low"].min()),
            "max52": num(h["High"].max()),
            "serie": [[i.date().isoformat(), num(c, 4)] for i, c in h["Close"].items()],
        })
        # intradiário: barra de hoje durante o pregão
        reg["intradiario"] = d_ult == AGORA.date() and AGORA.hour < 18
        # volatilidade anualizada (log-retornos diários)
        r = (h["Close"] / h["Close"].shift(1)).apply(lambda x: math.log(x) if x and x > 0 else None).dropna()
        if len(r) >= 60:
            reg["vol_diaria"] = num(r.std(), 6)
            reg["vol_anual_pct"] = num(r.std() * math.sqrt(252) * 100, 2)
            reg["n_retornos"] = int(len(r))

        if classe in ("Ações", "FIIs", "ETFs"):
            div = h["Dividends"] if "Dividends" in h else pd.Series(dtype=float)
            div = div[div > 0]
            ult_ano = div[div.index >= (h.index[-1] - pd.Timedelta(days=365))]
            if len(div):
                reg["ult_rend"] = num(div.iloc[-1])
                reg["ult_rend_data"] = div.index[-1].date().isoformat()
            if len(ult_ano) and reg["preco"]:
                reg["dy_12m_pct"] = num(ult_ano.sum() / reg["preco"] * 100, 2)
            elif classe != "ETFs":
                reg["dy_12m_pct"] = 0.0 if len(h) > 200 else None
            try:
                info = t.get_info() or {}
            except Exception as e:  # noqa: BLE001
                info = {}
                erro(f"info {cod}", e)
            if classe == "Ações":
                reg["pl"] = num(info.get("trailingPE"), 2)
            if classe == "FIIs":
                reg["pvp"] = num(info.get("priceToBook"), 2)
            ln = info.get("longName") or info.get("shortName")
            if ln:
                reg["nome_fonte"] = ln

        # validação temporal
        defasagem = (AGORA.date() - d_ult).days
        if defasagem <= 4:
            reg["status"] = "C"
        else:
            reg["status"] = "R"
            reg["nota"] = f"Último negócio em {d_ult.strftime('%d/%m/%Y')} ({defasagem} dias atrás)."
        if reg.get("intradiario"):
            reg["nota"] = (reg["nota"] + " Cotação intradiária, com atraso de cerca de 15 min.").strip()
    except Exception as e:  # noqa: BLE001
        reg["nota"] = "Erro de coleta: " + erro(f"ativo {cod}", e)
    return reg


# ---------------------------------------------------------------- IBGE (SIDRA)
def ipca_sidra():
    """IPCA mensal (v63) e acumulado em 12 meses (v2265), tabela 1737 do IBGE."""
    url = "https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/63,2265/p/last%2014"
    r = requests.get(url, headers={**UA, "Accept": "application/json"}, timeout=40)
    r.raise_for_status()
    linhas = r.json()[1:]
    mes, doze = [], []
    for x in linhas:
        if x.get("V") in (None, "", "...", "-"):
            continue
        p = x["D3C"]
        d = f"{p[:4]}-{p[4:6]}-01"
        (mes if x["D2C"] == "63" else doze).append((d, float(x["V"])))
    if not mes or not doze:
        raise ValueError("SIDRA sem dados")
    return sorted(mes), sorted(doze)


def reg_sidra(nome, s):
    link = "https://sidra.ibge.gov.br/tabela/1737"
    d, v = s[-1]
    defas = (AGORA.date() - date.fromisoformat(d)).days
    reg = {"nome": nome, "unidade": "%", "fonte": "IBGE — SIDRA, tabela 1737", "link": link,
           "valor": v, "data_ref": d, "status": "C" if defas <= 60 else "R", "serie": [[a, b] for a, b in s]}
    if len(s) > 1:
        reg["anterior"], reg["data_anterior"] = s[-2][1], s[-2][0]
    return reg


# ---------------------------------------------------------------- Banco Central
def sgs(codigo: int, dias: int = 400) -> list[tuple[str, float]]:
    ini = (AGORA.date() - timedelta(days=dias)).strftime("%d/%m/%Y")
    fim = AGORA.date().strftime("%d/%m/%Y")
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={ini}&dataFinal={fim}"
    r = requests.get(url, headers={**UA, "Accept": "application/json"}, timeout=40)
    r.raise_for_status()
    try:
        corpo = r.json()
    except ValueError as e:
        raise ValueError(f"resposta não é JSON (HTTP {r.status_code}, {r.headers.get('content-type')}): {r.text[:120]!r}") from e
    out = []
    for item in corpo:
        d = datetime.strptime(item["data"], "%d/%m/%Y").date().isoformat()
        out.append((d, float(str(item["valor"]).replace(",", "."))))
    if not out:
        raise ValueError("série vazia")
    return out


def link_sgs(codigo: int) -> str:
    return f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados/ultimos/12?formato=json"


def indicador_sgs(nome, codigo, unidade, dias=400, max_defasagem=10, serie=False):
    reg = {"nome": nome, "unidade": unidade, "fonte": f"Banco Central — SGS {codigo}", "link": link_sgs(codigo), "status": "N"}
    try:
        s = sgs(codigo, dias)
        d, v = s[-1]
        reg.update({"valor": v, "data_ref": d})
        defas = (AGORA.date() - date.fromisoformat(d)).days
        reg["status"] = "C" if defas <= max_defasagem else "R"
        if serie:
            reg["serie"] = [[a, b] for a, b in s]
        if len(s) > 1:
            reg["anterior"] = s[-2][1]
            reg["data_anterior"] = s[-2][0]
    except Exception as e:  # noqa: BLE001
        reg["nota"] = "Erro de coleta: " + erro(nome, e)
    return reg


def focus():
    base = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
    out = {"fonte": "Banco Central — Boletim Focus (Olinda)", "link": "https://www.bcb.gov.br/publicacoes/focus", "status": "N"}
    try:
        res, ant = {}, {}
        data_pub = data_ant = None
        for ind in ("IPCA", "Selic", "Câmbio", "PIB Total"):
            q = (f"ExpectativasMercadoAnuais?$top=120&$format=json&$orderby=Data%20desc"
                 f"&$filter=Indicador%20eq%20'{requests.utils.quote(ind)}'%20and%20baseCalculo%20eq%200"
                 f"&$select=Indicador,Data,DataReferencia,Mediana")
            r = requests.get(base + q, headers=UA, timeout=40)
            r.raise_for_status()
            vals = r.json().get("value", [])
            if not vals:
                continue
            ult = max(v["Data"] for v in vals)
            data_pub = max(data_pub or ult, ult)
            res[ind] = {v["DataReferencia"]: v["Mediana"] for v in vals if v["Data"] == ult}
            # mesma pesquisa uma semana antes (data mais recente até 7 dias antes)
            lim = (date.fromisoformat(ult) - timedelta(days=7)).isoformat()
            antes = [v["Data"] for v in vals if v["Data"] <= lim]
            if antes:
                d_ant = max(antes)
                ant[ind] = {v["DataReferencia"]: v["Mediana"] for v in vals if v["Data"] == d_ant}
                data_ant = max(data_ant or d_ant, d_ant)
        # IPCA mensal do mês corrente e do próximo
        q = ("ExpectativaMercadoMensais?$top=40&$format=json&$orderby=Data%20desc"
             "&$filter=Indicador%20eq%20'IPCA'%20and%20baseCalculo%20eq%200&$select=Data,DataReferencia,Mediana")
        r = requests.get(base + q, headers=UA, timeout=40)
        r.raise_for_status()
        vals = r.json().get("value", [])
        if vals:
            ult = max(v["Data"] for v in vals)
            res["IPCA mensal"] = {v["DataReferencia"]: v["Mediana"] for v in vals if v["Data"] == ult}
        out.update({"data_ref": data_pub, "medianas": res})
        if ant:
            out.update({"data_anterior": data_ant, "medianas_anterior": ant})
        out["status"] = "C" if res.get("IPCA") else "N"
    except Exception as e:  # noqa: BLE001
        out["nota"] = "Erro de coleta: " + erro("Focus", e)
    return out


# ---------------------------------------------------------------- Tesouro Direto
def tesouro():
    url = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/"
           "resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv")
    out = {"fonte": "Tesouro Transparente — Preços e taxas do Tesouro Direto", "link": "https://www.tesourodireto.com.br/titulos/precos-e-taxas.htm", "status": "N", "titulos": []}
    try:
        r = requests.get(url, headers=UA, timeout=120)
        r.raise_for_status()
        df = pd.read_csv(io.BytesIO(r.content), sep=";", decimal=",", encoding="latin-1")
        df.columns = [c.strip() for c in df.columns]
        df["Data Base"] = pd.to_datetime(df["Data Base"], dayfirst=True)
        df["Data Vencimento"] = pd.to_datetime(df["Data Vencimento"], dayfirst=True)
        ult = df["Data Base"].max()
        d = df[(df["Data Base"] == ult) & (df["Data Vencimento"] > ult)].copy()
        d = d.sort_values(["Tipo Titulo", "Data Vencimento"])
        for _, x in d.iterrows():
            out["titulos"].append({
                "titulo": f'{x["Tipo Titulo"]} {x["Data Vencimento"].year}',
                "tipo": x["Tipo Titulo"],
                "vencimento": x["Data Vencimento"].date().isoformat(),
                "taxa_compra": num(x.get("Taxa Compra Manha"), 2),
                "taxa_venda": num(x.get("Taxa Venda Manha"), 2),
                "pu_compra": num(x.get("PU Compra Manha"), 2),
            })
        out["data_ref"] = ult.date().isoformat()
        defas = (AGORA.date() - ult.date()).days
        out["status"] = "C" if defas <= 5 else "R"
        if out["status"] == "R":
            out["nota"] = "A base pública é atualizada com defasagem; taxas de referência."
    except Exception as e:  # noqa: BLE001
        out["nota"] = "Erro de coleta: " + erro("Tesouro Direto", e)
    return out


# ---------------------------------------------------------------- Notícias (RSS)
def noticias():
    consultas = ["Ibovespa", "Copom Selic", "IPCA inflação", "dólar real câmbio", "fundos imobiliários"]
    itens, vistos = [], set()
    for q in consultas:
        try:
            url = f"https://news.google.com/rss/search?q={requests.utils.quote(q)}+when:3d&hl=pt-BR&gl=BR&ceid=BR:pt-419"
            r = requests.get(url, headers=UA, timeout=30)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for it in root.iter("item"):
                titulo = (it.findtext("title") or "").strip()
                fonte = (it.findtext("source") or "").strip()
                if fonte and titulo.endswith(" - " + fonte):
                    titulo = titulo[: -len(" - " + fonte)]
                link = it.findtext("link") or ""
                pub = it.findtext("pubDate") or ""
                try:
                    dt = datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=timezone.utc).astimezone(BRT)
                except ValueError:
                    continue
                chave = titulo.lower()[:80]
                if chave in vistos:
                    continue
                vistos.add(chave)
                itens.append({"titulo": titulo, "veiculo": fonte or "não identificado", "data": dt.isoformat(), "link": link, "tema": q})
        except Exception as e:  # noqa: BLE001
            erro(f"notícias {q}", e)
    itens.sort(key=lambda x: x["data"], reverse=True)
    itens = itens[:24]
    resolver_links(itens)
    return itens


def resolver_links(itens: list[dict]) -> None:
    """Troca o link do Google News pelo endereço final da matéria. Se não der,
    mantém o link do Google News (que redireciona para a matéria)."""
    try:
        from googlenewsdecoder import gnewsdecoder
    except Exception as e:  # noqa: BLE001
        erro("googlenewsdecoder", e)
        return
    ok, motivo = 0, ""
    for x in itens:
        if "news.google.com" not in x.get("link", ""):
            continue
        try:
            r = gnewsdecoder(x["link"], interval=1)
            url = (r or {}).get("decoded_url") or ""
            if (r.get("success") or r.get("status")) and url.startswith("https://") and "news.google.com" not in url:
                x["link_google"] = x["link"]
                x["link"] = url
                x["dominio"] = url.split("/")[2].removeprefix("www.")
                ok += 1
            elif not motivo:
                motivo = str((r or {}).get("message") or r)[:200]
        except Exception as e:  # noqa: BLE001
            erro("link da notícia", e)
    log(f"links diretos de notícias: {ok}/{len(itens)}")
    if ok == 0 and motivo:
        ERROS.append("links das notícias: " + motivo)


# ---------------------------------------------------------------- Agenda
# Links conferidos em pesquisa (18/12/2026). Data sem link conhecido sai sem link
# e o painel mostra "fonte não confirmada". Nunca montar endereço por padrão.
FONTE_NATAL_2026 = ("B3", "https://www.b3.com.br/pt_br/noticias/confira-o-funcionamento-da-b3-nos-feriados-de-natal-e-ano-novo.htm")
FONTE_FERIADOS = {
    "2026": ("B3", "https://www.b3.com.br/pt_br/noticias/calendario-de-negociacao-da-b3-confira-o-funcionamento-da-bolsa-em-2026.htm"),
    "2027": ("B3 · Ofício Circular 057/2026", "https://www.b3.com.br/data/files/30/44/54/98/ECAE1A108E6A2C1AAC094EA8/OC%20057-2026-VNC%20CALENDARIO%20DE%20FERIADOS%20EM%202027%20E%20FUNCIONAMENTO%20DA%20B3%20EM%2010022027%20QUARTAFEIRA%20DE%20CINZAS_PT.pdf"),
}


# Datas oficiais conferidas em 18/12/2026 (Copom: calendário 2027 do BC; IBGE: calendário
# de divulgações). Horários: decisão do Copom a partir das 18h30; IBGE às 9h.
LINK_COPOM_2027 = ("InvestNews · calendário do Copom 2027", "https://investnews.com.br/economia/calendario-do-copom-2027-selic-juros/")
LINK_IBGE = ("IBGE · calendário de divulgações", "https://www.ibge.gov.br/calendario/conjunturais.html")
CALENDARIO_FIXO = [
    ("2026-12-23", "09:00", "IPCA-15 de dezembro (IBGE)", "ibge", LINK_IBGE),
    ("2027-01-12", "09:00", "IPCA de dezembro de 2026 (IBGE)", "ibge", LINK_IBGE),
] + [(d, "18:30", "Copom: decisão da Selic", "copom", LINK_COPOM_2027) for d in (
    "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-16", "2027-08-04", "2027-09-22", "2027-10-27", "2027-12-08")]


def agenda(feriados: dict[str, str], focus_link: str | None) -> list[dict]:
    hoje = AGORA.date()
    ini, fim = hoje - timedelta(days=7), hoje + timedelta(days=21)
    ev = []
    for d, nome in feriados.items():
        dt = date.fromisoformat(d)
        if not (ini <= dt <= fim):
            continue
        if d in ("2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"):
            fonte, link = FONTE_NATAL_2026
        else:
            fonte, link = FONTE_FERIADOS.get(d[:4], (None, None))
        ev.append({"data": d, "hora": None, "titulo": f"{nome} · sem pregão na B3", "tipo": "feriado", "fonte": fonte, "link": link})
    dt = ini
    while dt <= fim:
        if dt.weekday() == 0 and dt.isoformat() not in feriados:
            ev.append({"data": dt.isoformat(), "hora": "08:30", "titulo": "Boletim Focus (Banco Central)", "tipo": "focus", "fonte": "Banco Central", "link": focus_link})
        dt += timedelta(days=1)
    for d, hora, titulo, tipo, (fonte, link) in CALENDARIO_FIXO:
        if ini <= date.fromisoformat(d) <= hoje + timedelta(days=45):
            ev.append({"data": d, "hora": hora, "titulo": titulo, "tipo": tipo, "fonte": fonte, "link": link})
    ev.sort(key=lambda x: (x["data"], x["hora"] or ""))
    return ev


# ---------------------------------------------------------------- continuidade
def reaproveitar_anterior(dados: dict) -> None:
    """Se uma fonte falhou agora, mantém o último valor válido do arquivo
    anterior, rebaixado para 'R' e com a data original visível. Nunca promove
    um dado antigo a 'C'."""
    if not os.path.exists(SAIDA):
        return
    try:
        with open(SAIDA, encoding="utf-8") as f:
            ant = json.load(f)
    except Exception as e:  # noqa: BLE001
        erro("leitura do arquivo anterior", e)
        return

    def herdar(novo: dict, velho: dict | None) -> dict:
        if not velho or novo.get("status") != "N" or velho.get("status") == "N":
            return novo
        v = dict(velho)
        v["status"] = "R"
        if velho.get("herdado"):
            return v
        v["herdado"] = True
        v["nota"] = "Último valor disponível."
        return v

    velhos = {a["id"]: a for a in ant.get("ativos", [])}
    dados["ativos"] = [herdar(a, velhos.get(a["id"])) for a in dados["ativos"]]
    for k, v in dados["macro"].items():
        dados["macro"][k] = herdar(v, ant.get("macro", {}).get(k))
    for k in ("focus", "tesouro"):
        dados[k] = herdar(dados[k], ant.get(k))
    if "ipca_ano" not in dados["macro"] and ant.get("macro", {}).get("ipca_ano"):
        dados["macro"]["ipca_ano"] = dict(ant["macro"]["ipca_ano"], status="R")
    if not dados.get("noticias") and ant.get("noticias"):
        dados["noticias"] = ant["noticias"]


# ---------------------------------------------------------------- principal
def main() -> int:
    feriados = calendario_b3([AGORA.year - 1, AGORA.year, AGORA.year + 1])
    dados = {
        "gerado_em": AGORA.isoformat(timespec="seconds"),
        "mercado": situacao_mercado(feriados),
        "feriados_b3": {k: v for k, v in feriados.items() if k >= (AGORA.date() - timedelta(days=30)).isoformat()},
        "ativos": [],
    }
    for a in ATIVOS:
        log("coletando " + a[1])
        dados["ativos"].append(coletar_ativo(*a))

    dados["macro"] = {
        "selic": indicador_sgs("Selic meta", 432, "% a.a.", dias=60, max_defasagem=7, serie=True),
        "cdi": indicador_sgs("CDI anualizado", 4389, "% a.a.", dias=60, max_defasagem=7, serie=True),
        "ipca_mes": indicador_sgs("IPCA mensal", 433, "%", dias=500, max_defasagem=60, serie=True),
        "ipca_12m": indicador_sgs("IPCA acumulado em 12 meses", 13522, "%", dias=500, max_defasagem=60, serie=True),
        "ptax": indicador_sgs("Dólar PTAX venda", 1, "R$", dias=45, max_defasagem=7, serie=True),
    }
    if dados["macro"]["ipca_mes"]["status"] == "N" or dados["macro"]["ipca_12m"]["status"] == "N":
        try:
            mes, doze = ipca_sidra()
            dados["macro"]["ipca_mes"] = reg_sidra("IPCA mensal", mes)
            dados["macro"]["ipca_12m"] = reg_sidra("IPCA acumulado em 12 meses", doze)
        except Exception as e:  # noqa: BLE001
            erro("IPCA (IBGE SIDRA)", e)
    # IPCA acumulado no ano corrente, a partir da série mensal
    try:
        m = dados["macro"]["ipca_mes"].get("serie", [])
        ano = max(x[0][:4] for x in m)
        ac = 1.0
        meses = [x for x in m if x[0].startswith(ano)]
        for _, v in meses:
            ac *= 1 + v / 100
        dados["macro"]["ipca_ano"] = {"valor": round((ac - 1) * 100, 2), "ano": int(ano), "meses": len(meses), "status": dados["macro"]["ipca_mes"]["status"], "fonte": "Cálculo do painel sobre a série mensal do IPCA", "link": dados["macro"]["ipca_mes"].get("link")}
    except Exception as e:  # noqa: BLE001
        erro("IPCA no ano", e)
    dados["focus"] = focus()
    dados["tesouro"] = tesouro()
    dados["noticias"] = [x for x in noticias() if x.get("link", "").startswith("https://")]
    dados["agenda"] = agenda(feriados, dados["focus"].get("link"))
    dados["erros"] = ERROS

    reaproveitar_anterior(dados)
    ok = sum(1 for a in dados["ativos"] if a["status"] != "N")
    log(f"ativos com dados: {ok}/{len(dados['ativos'])} · erros: {len(ERROS)}")

    # Proteção: se quase tudo falhou, não sobrescreve o arquivo anterior
    if ok < 3 and os.path.exists(SAIDA):
        log("Coleta insuficiente; mantendo o arquivo anterior.")
        return 1
    os.makedirs(os.path.dirname(SAIDA), exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
