"""Proveedor Yahoo Finance (vía yfinance). Gratis, sin clave, límites no publicados."""
import time

import pandas as pd
import yfinance as yf

from .base import DataUnavailable

COLS = ["Open", "High", "Low", "Close", "Volume"]


def _naive(df):
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    return df


def _retry(fn, tries=3):
    last = None
    for i in range(tries):
        try:
            return fn()
        except DataUnavailable as e:
            last = e
        except Exception as e:  # límite de pedidos, red, cambios de Yahoo
            last = e
        if i < tries - 1:
            time.sleep(1.5 * (i + 1))
    raise DataUnavailable(str(last))


class YahooProvider:
    name = "Yahoo Finance"

    def history(self, ticker):
        def go():
            df = yf.Ticker(ticker).history(period="max", auto_adjust=True)
            if df.empty:
                raise DataUnavailable(f"Sin historial para {ticker}")
            return _naive(df[COLS])
        return _retry(go)

    def history_many(self, tickers):
        if len(tickers) == 1:
            return {tickers[0]: self.history(tickers[0])}

        def go():
            raw = yf.download(tickers, period="max", auto_adjust=True, progress=False,
                              group_by="ticker", threads=True)
            if raw.empty:
                raise DataUnavailable("Descarga vacía")
            return raw
        raw = _retry(go)
        out = {}
        for t in tickers:
            if t in raw.columns.get_level_values(0):
                df = raw[t].dropna(subset=["Close"])
                if not df.empty:
                    out[t] = _naive(df[COLS].copy())
        return out

    def info(self, ticker):
        def go():
            info = yf.Ticker(ticker).info
            if not info or not (info.get("longName") or info.get("shortName")
                                or info.get("currentPrice") or info.get("regularMarketPrice")):
                raise DataUnavailable(f"Ficha vacía para {ticker}")
            return info
        return _retry(go)

    def statements(self, ticker):
        t = yf.Ticker(ticker)
        out = {"income": t.financials, "balance": t.balance_sheet, "cashflow": t.cashflow}
        if all(df is None or df.empty for df in out.values()):
            raise DataUnavailable(f"Sin estados para {ticker}")
        return out

    def fundamentals(self, ticker):
        """Estados trimestrales y anuales para construir series LTM (precio vs P/E, P/FCF…)."""
        t = yf.Ticker(ticker)
        out = {"q_income": t.quarterly_income_stmt, "q_cash": t.quarterly_cashflow,
               "a_income": t.income_stmt, "a_cash": t.cashflow}
        if all(df is None or df.empty for df in out.values()):
            raise DataUnavailable(f"Sin estados para {ticker}")
        return out

    def eps(self, ticker):
        t = yf.Ticker(ticker)
        try:
            e = t.get_earnings_dates(limit=60)  # ~15 años de trimestres
            if e is not None and not e.empty and "Reported EPS" in e.columns:
                df = e.dropna(subset=["Reported EPS"])[["Reported EPS"]].rename(columns={"Reported EPS": "EPS"})
                df = _naive(df)
                if not df.empty:
                    return df.sort_index()
        except Exception:
            pass
        try:
            q = t.quarterly_financials
            row = next((r for r in ("Diluted EPS", "Basic EPS") if r in q.index), None)
            if row:
                df = q.loc[row].dropna().to_frame(name="EPS")
                df.index = pd.to_datetime(df.index)
                return df.sort_index()
        except Exception:
            pass
        raise DataUnavailable(f"Sin EPS para {ticker}")
