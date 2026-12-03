"""Proveedor Financial Modeling Prep (respaldo). Plan gratis: 250 pedidos por día.

Se activa solo si hay una clave en la variable de entorno FMP_API_KEY o en
.streamlit/secrets.toml (FMP_API_KEY = "..."). Sin clave, la app usa solo Yahoo.

Hoy cubre precios y ficha básica. Ratios y estados se suman en la Fase 3.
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


class FMPProvider:
    name = "Financial Modeling Prep"

    def __init__(self, key: str):
        self.key = key

    def _get(self, path, **params):
        r = requests.get(f"{BASE}/{path}", params={**params, "apikey": self.key}, timeout=20)
        if r.status_code != 200:
            raise DataUnavailable(f"FMP {path}: HTTP {r.status_code}")
        data = r.json()
        if isinstance(data, dict) and ("Error Message" in data or "error" in data):
            raise DataUnavailable(f"FMP {path}: {data}")
        return data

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
        return out

    def info(self, ticker):
        data = self._get("profile", symbol=ticker)
        p = data[0] if isinstance(data, list) and data else None
        if not p:
            raise DataUnavailable(f"FMP sin ficha para {ticker}")
        price = p.get("price")
        return {  # mapeo a la nomenclatura de Yahoo que usan las vistas
            "longName": p.get("companyName"), "currentPrice": price, "marketCap": p.get("marketCap"),
            "beta": p.get("beta"), "sector": p.get("sector"), "industry": p.get("industry"),
            "exchange": p.get("exchange"), "currency": p.get("currency"),
            "dividendRate": p.get("lastDividend") or p.get("lastDiv"),
        }

    def statements(self, ticker):
        raise NotImplementedError

    def eps(self, ticker):
        raise NotImplementedError

    def fundamentals(self, ticker):
        raise NotImplementedError
