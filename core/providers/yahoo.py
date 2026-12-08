"""Proveedor Yahoo Finance (vía yfinance). Gratis, sin clave, límites no publicados.

Si Yahoo bloquea (HTTP 429, "Invalid Crumb", "User is unable to access this feature"),
el proveedor entra en pausa PAUSE_MINUTES y responde al instante con ProviderBlocked,
así la app pasa directo al siguiente proveedor sin seguir golpeando a Yahoo.
"""
import logging
import threading
import time
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf

from .base import DataUnavailable, ProviderBlocked

COLS = ["Open", "High", "Low", "Close", "Volume"]
PAUSE_MINUTES = 15
_BLOCK_MARKERS = ("429", "too many requests", "rate limit", "rate-limited", "invalid crumb",
                  "unauthorized", "unable to access")

_state = {"until": None, "reason": ""}
_state_lock = threading.Lock()


# --- Pausa ante bloqueos -----------------------------------------------------------
def blocked_until():
    """Hora hasta la que Yahoo está en pausa, o None si está habilitado."""
    with _state_lock:
        until = _state["until"]
        if until and datetime.now() >= until:
            _state["until"] = None
            until = None
    return until


def _pause(reason: str):
    with _state_lock:
        _state["until"] = datetime.now() + timedelta(minutes=PAUSE_MINUTES)
        _state["reason"] = reason[:200]


def _looks_blocked(text: str) -> bool:
    t = text.lower()
    return any(m in t for m in _BLOCK_MARKERS)


class _Sniffer(logging.Handler):
    """yfinance a veces no lanza excepción: solo registra el 401/429 en su logger y
    devuelve vacío. Este handler escucha ese logger para detectarlo."""

    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.hit = ""

    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            return
        if _looks_blocked(msg):
            self.hit = msg


def _call(fn, label: str, tries: int = 3):
    """Ejecuta una consulta a Yahoo con reintentos, salvo que detecte un bloqueo."""
    until = blocked_until()
    if until:
        raise ProviderBlocked(f"Yahoo en pausa hasta {until:%H:%M}")
    log = logging.getLogger("yfinance")
    sniff = _Sniffer()
    log.addHandler(sniff)
    last = None
    try:
        for i in range(tries):
            try:
                return fn()
            except Exception as e:  # DataUnavailable incluido
                last = e
            if _looks_blocked(f"{type(last).__name__} {last}") or sniff.hit:
                reason = sniff.hit or str(last)
                _pause(reason)
                raise ProviderBlocked(f"Yahoo bloqueó la consulta ({label}): {reason}")
            if i < tries - 1:
                time.sleep(1.5 * (i + 1))
    finally:
        log.removeHandler(sniff)
    raise DataUnavailable(f"{label}: {last}")


def _naive(df):
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    return df


# --- Proveedor ---------------------------------------------------------------------
class YahooProvider:
    name = "Yahoo Finance"

    def history(self, ticker):
        def go():
            df = yf.Ticker(ticker).history(period="max", auto_adjust=True)
            if df.empty:
                raise DataUnavailable(f"Sin historial para {ticker}")
            return _naive(df[COLS])
        return _call(go, f"historial {ticker}")

    def history_many(self, tickers):
        if len(tickers) == 1:
            return {tickers[0]: self.history(tickers[0])}

        def go():
            raw = yf.download(tickers, period="max", auto_adjust=True, progress=False,
                              group_by="ticker", threads=True)
            if raw.empty:
                raise DataUnavailable("Descarga vacía")
            return raw
        raw = _call(go, "descarga en lote")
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
        return _call(go, f"ficha {ticker}")

    def statements(self, ticker):
        def go():
            t = yf.Ticker(ticker)
            out = {"income": t.financials, "balance": t.balance_sheet, "cashflow": t.cashflow}
            if all(df is None or df.empty for df in out.values()):
                raise DataUnavailable(f"Sin estados para {ticker}")
            return out
        return _call(go, f"estados {ticker}", tries=1)

    def fundamentals(self, ticker):
        """Estados trimestrales y anuales para construir series LTM (precio vs P/E, P/FCF…)."""
        def go():
            t = yf.Ticker(ticker)
            out = {"q_income": t.quarterly_income_stmt, "q_cash": t.quarterly_cashflow,
                   "a_income": t.income_stmt, "a_cash": t.cashflow}
            if all(df is None or df.empty for df in out.values()):
                raise DataUnavailable(f"Sin estados para {ticker}")
            return out
        return _call(go, f"fundamentales {ticker}", tries=1)

    def eps(self, ticker):
        def go():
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
            q = t.quarterly_financials
            row = next((r for r in ("Diluted EPS", "Basic EPS") if r in q.index), None)
            if row:
                df = q.loc[row].dropna().to_frame(name="EPS")
                df.index = pd.to_datetime(df.index)
                return df.sort_index()
            raise DataUnavailable(f"Sin EPS para {ticker}")
        return _call(go, f"EPS {ticker}", tries=1)
