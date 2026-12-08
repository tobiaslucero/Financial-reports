"""Proveedor Financial Modeling Prep (respaldo de Yahoo).

Se activa solo si hay una clave en la variable de entorno FMP_API_KEY o en
.streamlit/secrets.toml (FMP_API_KEY = "..."). Sin clave, la app usa solo Yahoo.

Plan gratis (Basic): 250 pedidos por día. La ficha (profile) cubre cualquier acción de
EE.UU., pero precios, estados, ratios y EPS solo cubren una lista de ~87 empresas grandes
(AAPL, TSLA, AMZN…), con hasta 5 períodos. Fuera de esa lista FMP responde con error y la
app muestra lo último guardado o "N/D".

Los datos se devuelven con la misma nomenclatura que Yahoo, así las vistas no cambian.
"""
import os

import pandas as pd
import requests

from .base import DataUnavailable

BASE = "https://financialmodelingprep.com/stable"


def api_key() -> str | None:
    key = os.environ.get("FMP_API_KEY")
    if key:
        return key
    try:
        import streamlit as st
        return st.secrets.get("FMP_API_KEY")
    except Exception:
        return None


def _first(d: dict, *names):
    """Primer campo presente y numérico (FMP cambió nombres entre versiones de su API)."""
    for n in names:
        v = d.get(n)
        if isinstance(v, (int, float)) and v == v:
            return v
    return None


# Partidas de los estados: nombre de Yahoo ← posibles campos de FMP
INCOME_ROWS = {
    "Total Revenue": ("revenue",),
    "Gross Profit": ("grossProfit",),
    "Operating Income": ("operatingIncome",),
    "EBITDA": ("ebitda",),
    "Net Income": ("netIncome",),
    "Diluted EPS": ("epsDiluted", "epsdiluted"),
    "Basic EPS": ("eps",),
    "Diluted Average Shares": ("weightedAverageShsOutDil",),
    "Basic Average Shares": ("weightedAverageShsOut",),
}
BALANCE_ROWS = {
    "Total Assets": ("totalAssets",),
    "Total Liabilities Net Minority Interest": ("totalLiabilities",),
    "Stockholders Equity": ("totalStockholdersEquity",),
    "Cash And Cash Equivalents": ("cashAndCashEquivalents",),
    "Total Debt": ("totalDebt",),
    "Net Debt": ("netDebt",),
    "Current Assets": ("totalCurrentAssets",),
    "Current Liabilities": ("totalCurrentLiabilities",),
}
CASH_ROWS = {
    "Operating Cash Flow": ("operatingCashFlow", "netCashProvidedByOperatingActivities"),
    "Capital Expenditure": ("capitalExpenditure",),
    "Free Cash Flow": ("freeCashFlow",),
    "Cash Dividends Paid": ("dividendsPaid", "commonDividendsPaid"),
    "Repurchase Of Capital Stock": ("commonStockRepurchased",),
}


def _to_statement(rows: list[dict], mapping: dict) -> pd.DataFrame:
    """Lista de períodos de FMP → DataFrame estilo Yahoo (filas = partidas, columnas = fechas)."""
    if not rows:
        return pd.DataFrame()
    data = {}
    for r in rows:
        if not r.get("date"):
            continue
        data[pd.Timestamp(r["date"])] = {label: _first(r, *names) for label, names in mapping.items()}
    df = pd.DataFrame(data)
    return df[sorted(df.columns, reverse=True)].dropna(how="all")


class FMPProvider:
    name = "Financial Modeling Prep"

    def __init__(self, key: str):
        self.key = key

    def _get(self, path, **params):
        try:
            r = requests.get(f"{BASE}/{path}", params={**params, "apikey": self.key}, timeout=20)
        except requests.RequestException as e:
            raise DataUnavailable(f"FMP {path}: {e}")
        if r.status_code != 200:
            raise DataUnavailable(f"FMP {path}: HTTP {r.status_code} {r.text[:120]}")
        data = r.json()
        if isinstance(data, dict) and ("Error Message" in data or "error" in data):
            raise DataUnavailable(f"FMP {path}: {data}")
        return data

    def _rows(self, path, **params) -> list[dict]:
        data = self._get(path, **params)
        return data if isinstance(data, list) else []

    # --- Precios ---------------------------------------------------------------------
    def history(self, ticker):
        data = self._get("historical-price-eod/full", symbol=ticker)
        rows = data.get("historical", []) if isinstance(data, dict) else data
        if not rows:
            raise DataUnavailable(f"FMP sin historial para {ticker}")
        df = pd.DataFrame(rows)
        # Si FMP trae cierre ajustado, se re-escala OHLC para que coincida con Yahoo (auto_adjust).
        if "adjClose" in df and df["adjClose"].notna().all():
            f = df["adjClose"] / df["close"]
            for c in ("open", "high", "low"):
                df[c] = df[c] * f
            df["close"] = df["adjClose"]
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date").sort_index()
        df = df.rename(columns=str.capitalize)[["Open", "High", "Low", "Close", "Volume"]]
        df.index.name = None
        return df

    def history_many(self, tickers):
        out = {}
        for t in tickers:
            try:
                out[t] = self.history(t)
            except DataUnavailable:
                pass
        if not out:
            raise DataUnavailable("FMP sin historial para ningún ticker")
        return out

    # --- Ficha y ratios --------------------------------------------------------------
    def info(self, ticker):
        prof = self._rows("profile", symbol=ticker)
        if not prof:
            raise DataUnavailable(f"FMP sin ficha para {ticker}")
        p = prof[0]
        info = {
            "longName": p.get("companyName"), "currentPrice": p.get("price"), "marketCap": _first(p, "marketCap", "mktCap"),
            "beta": p.get("beta"), "sector": p.get("sector"), "industry": p.get("industry"),
            "exchange": p.get("exchange") or p.get("exchangeShortName"), "currency": p.get("currency"),
            "dividendRate": _first(p, "lastDividend", "lastDiv"), "averageVolume": _first(p, "averageVolume", "volAvg"),
        }
        # Ratios y métricas TTM: en el plan gratis solo para la lista de ~87 empresas.
        r = m = {}
        try:
            rows = self._rows("ratios-ttm", symbol=ticker)
            r = rows[0] if rows else {}
        except DataUnavailable:
            pass
        try:
            rows = self._rows("key-metrics-ttm", symbol=ticker)
            m = rows[0] if rows else {}
        except DataUnavailable:
            pass
        de = _first(r, "debtToEquityRatioTTM", "debtEquityRatioTTM")
        info.update({
            "trailingPE": _first(r, "priceToEarningsRatioTTM", "peRatioTTM"),
            "pegRatio": _first(r, "priceToEarningsGrowthRatioTTM", "pegRatioTTM"),
            "priceToSalesTrailing12Months": _first(r, "priceToSalesRatioTTM", "priceSalesRatioTTM"),
            "priceToBook": _first(r, "priceToBookRatioTTM", "priceBookValueRatioTTM"),
            "enterpriseToEbitda": _first(m, "evToEBITDATTM", "enterpriseValueOverEBITDATTM")
                                  or _first(r, "enterpriseValueMultipleTTM"),
            "grossMargins": _first(r, "grossProfitMarginTTM"),
            "operatingMargins": _first(r, "operatingProfitMarginTTM"),
            "profitMargins": _first(r, "netProfitMarginTTM"),
            "returnOnEquity": _first(m, "returnOnEquityTTM") or _first(r, "returnOnEquityTTM"),
            "returnOnAssets": _first(m, "returnOnAssetsTTM") or _first(r, "returnOnAssetsTTM"),
            "currentRatio": _first(r, "currentRatioTTM") or _first(m, "currentRatioTTM"),
            "quickRatio": _first(r, "quickRatioTTM"),
            "debtToEquity": de * 100 if de is not None else None,  # Yahoo lo da en %
            "payoutRatio": _first(r, "dividendPayoutRatioTTM", "payoutRatioTTM"),
            "enterpriseValue": _first(m, "enterpriseValueTTM"),
            "fcfYield": _first(m, "freeCashFlowYieldTTM"),
            "netDebtToEbitda": _first(m, "netDebtToEBITDATTM"),
        })
        return {k: v for k, v in info.items() if v is not None}

    # --- Estados y EPS ---------------------------------------------------------------
    def statements(self, ticker):
        out = {}
        for key, path, mapping in (("income", "income-statement", INCOME_ROWS),
                                   ("balance", "balance-sheet-statement", BALANCE_ROWS),
                                   ("cashflow", "cash-flow-statement", CASH_ROWS)):
            try:
                out[key] = _to_statement(self._rows(path, symbol=ticker, period="annual", limit=5), mapping)
            except DataUnavailable:
                out[key] = pd.DataFrame()
        if all(df.empty for df in out.values()):
            raise DataUnavailable(f"FMP sin estados para {ticker}")
        return out

    def fundamentals(self, ticker):
        out = {}
        for key, path, mapping, period in (("q_income", "income-statement", INCOME_ROWS, "quarter"),
                                           ("q_cash", "cash-flow-statement", CASH_ROWS, "quarter"),
                                           ("a_income", "income-statement", INCOME_ROWS, "annual"),
                                           ("a_cash", "cash-flow-statement", CASH_ROWS, "annual")):
            try:
                out[key] = _to_statement(self._rows(path, symbol=ticker, period=period, limit=5), mapping)
            except DataUnavailable:
                out[key] = pd.DataFrame()
        if all(df.empty for df in out.values()):
            raise DataUnavailable(f"FMP sin estados para {ticker}")
        return out

    def eps(self, ticker):
        rows = self._rows("income-statement", symbol=ticker, period="quarter", limit=5)
        pts = {pd.Timestamp(r["date"]): _first(r, "epsDiluted", "epsdiluted", "eps") for r in rows if r.get("date")}
        s = pd.Series({k: v for k, v in pts.items() if v is not None}, dtype=float).sort_index()
        if s.empty:
            raise DataUnavailable(f"FMP sin EPS para {ticker}")
        return s.to_frame("EPS")
