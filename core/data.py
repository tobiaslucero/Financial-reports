"""Punto único de acceso a datos para las vistas.

Flujo: vista → data.py → (¿dato vigente en DuckDB?) → sí: se lee local
                                                  → no: proveedores en cadena → se guarda
Si todos los proveedores fallan y hay algo guardado, se devuelve igual marcado como
desactualizado (attrs["stale"] en DataFrames, clave "_stale" en dicts).
"""
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from core import store
from core.providers import DataUnavailable, get_providers, status

# Cada cuánto se vuelve a pedir cada tipo de dato al proveedor
TTL = {
    "prices": timedelta(hours=1),
    "info": timedelta(hours=12),
    "statements": timedelta(days=7),
    "eps": timedelta(days=1),
    "fundamentals": timedelta(days=1),
}

PERIODS = {
    "1mo": pd.DateOffset(months=1), "3mo": pd.DateOffset(months=3), "6mo": pd.DateOffset(months=6),
    "ytd": "ytd", "1y": pd.DateOffset(years=1), "2y": pd.DateOffset(years=2),
    "5y": pd.DateOffset(years=5), "10y": pd.DateOffset(years=10), "max": None,
}


# --- Utilidades internas ------------------------------------------------------------
def _is_fresh(kind: str, ticker: str) -> bool:
    ts, _ = store.last_update(kind, ticker)
    return ts is not None and datetime.now() - ts < TTL[kind]


def _fetch(method: str, *args):
    """Prueba cada proveedor en orden. Devuelve (resultado, nombre_proveedor)."""
    errors = []
    for p in get_providers():
        try:
            return getattr(p, method)(*args), p.name
        except NotImplementedError:
            continue
        except Exception as e:
            errors.append(f"{p.name}: {e}")
    raise DataUnavailable(" | ".join(errors) or "Ningún proveedor soporta este dato")


def _meta(kind: str, ticker: str, stale: bool) -> dict:
    ts, src = store.last_update(kind, ticker)
    return {"source": src, "updated_at": ts, "stale": stale}


def slice_period(df: pd.DataFrame, period: str) -> pd.DataFrame:
    off = PERIODS.get(period)
    if df.empty or off is None:
        return df
    end = df.index.max()
    start = pd.Timestamp(year=end.year, month=1, day=1) if off == "ytd" else end - off
    return df[df.index >= start]


# --- API pública -------------------------------------------------------------------
@st.cache_data(ttl=300, show_spinner=False)
def get_history(symbol: str, period: str = "max") -> pd.DataFrame:
    stale = False
    if not _is_fresh("prices", symbol):
        try:
            df, src = _fetch("history", symbol)
            store.save_prices(symbol, df, src)
        except DataUnavailable:
            stale = True
    df = store.load_prices(symbol)
    if df.empty:
        raise DataUnavailable(f"Sin historial para {symbol}")
    out = slice_period(df, period)
    out.attrs = _meta("prices", symbol, stale)
    return out


@st.cache_data(ttl=300, show_spinner=False)
def get_prices(tickers: tuple, period: str = "1y") -> pd.DataFrame:
    """Cierres ajustados, una columna por ticker. Descarga en lote solo los vencidos."""
    tickers = list(dict.fromkeys(tickers))
    pending = [t for t in tickers if not _is_fresh("prices", t)]
    failed = []
    if pending:
        try:
            got, src = _fetch("history_many", pending)
        except DataUnavailable:
            got, src = {}, None
        for t, df in got.items():
            store.save_prices(t, df, src)
        failed = [t for t in pending if t not in got]
    closes = store.load_closes(tickers)
    if closes.empty:
        raise DataUnavailable("Sin precios")
    out = slice_period(closes, period).dropna(how="all")
    out.attrs = {"stale": [t for t in failed if t in out.columns]}
    return out


def _cached_blob(kind: str, symbol: str, method: str, to_payload, from_payload):
    stale = False
    if not _is_fresh(kind, symbol):
        try:
            obj, src = _fetch(method, symbol)
            store.save_blob(kind, symbol, to_payload(obj), src)
        except DataUnavailable:
            stale = True
    payload = store.load_blob(kind, symbol)
    if payload is None:
        raise DataUnavailable(f"Sin {kind} para {symbol}")
    return from_payload(payload), _meta(kind, symbol, stale)


@st.cache_data(ttl=300, show_spinner=False)
def get_info(symbol: str) -> dict:
    info, meta = _cached_blob("info", symbol, "info", lambda x: x, lambda x: x)
    return {**info, "_source": meta["source"], "_updated": meta["updated_at"], "_stale": meta["stale"]}


@st.cache_data(ttl=3600, show_spinner=False)
def get_statements(symbol: str) -> dict:
    """{'income', 'balance', 'cashflow'} → DataFrame (o None)."""
    to_p = lambda d: {k: store.df_to_payload(v) for k, v in d.items()}
    from_p = lambda d: {k: store.payload_to_df(v) for k, v in d.items()}
    try:
        data, _ = _cached_blob("statements", symbol, "statements", to_p, from_p)
        return data
    except DataUnavailable:
        return {"income": None, "balance": None, "cashflow": None}


@st.cache_data(ttl=3600, show_spinner=False)
def get_eps(symbol: str):
    try:
        df, _ = _cached_blob("eps", symbol, "eps", store.df_to_payload, store.payload_to_df)
    except DataUnavailable:
        return None
    if df is not None:
        df.index = pd.to_datetime(df.index)
    return df


@st.cache_data(ttl=3600, show_spinner=False)
def get_fundamentals(symbol: str) -> dict:
    """Estados trimestrales y anuales + EPS reportado, para las series LTM."""
    to_p = lambda d: {k: store.df_to_payload(v) for k, v in d.items()}
    from_p = lambda d: {k: store.payload_to_df(v) for k, v in d.items()}
    try:
        data, _ = _cached_blob("fundamentals", symbol, "fundamentals", to_p, from_p)
    except DataUnavailable:
        data = {}
    data["eps"] = get_eps(symbol)
    return data


def provider_notice() -> str | None:
    """Mensaje para la interfaz si Yahoo está en pausa por bloqueo."""
    st_ = status()
    until = st_["yahoo_paused_until"]
    if not until:
        return None
    if st_["fmp_enabled"]:
        return (f"Yahoo Finance bloqueó las consultas: en pausa hasta las {until:%H:%M}. "
                "Mientras tanto se usa Financial Modeling Prep y los datos guardados.")
    return (f"Yahoo Finance bloqueó las consultas: en pausa hasta las {until:%H:%M}. "
            "Se muestran los datos guardados. Configurá FMP_API_KEY para tener un respaldo.")
