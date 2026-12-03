"""Almacén local en DuckDB (data/market.duckdb).

La app lee siempre de acá; los proveedores (Yahoo, FMP…) solo se consultan cuando un
dato está vencido. Si el proveedor falla, se sirve lo último guardado.
"""
import json
import threading
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "market.duckdb"
_lock = threading.Lock()
_con = None

PRICE_COLS = ["Open", "High", "Low", "Close", "Volume"]


def _conn():
    global _con
    if _con is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _con = duckdb.connect(str(DB_PATH))
        _con.execute("""
            CREATE TABLE IF NOT EXISTS prices (
                ticker VARCHAR, date DATE, open DOUBLE, high DOUBLE, low DOUBLE,
                close DOUBLE, volume DOUBLE, PRIMARY KEY (ticker, date))""")
        _con.execute("""
            CREATE TABLE IF NOT EXISTS updates (
                kind VARCHAR, ticker VARCHAR, source VARCHAR, updated_at TIMESTAMP,
                PRIMARY KEY (kind, ticker))""")
        _con.execute("""
            CREATE TABLE IF NOT EXISTS blobs (
                kind VARCHAR, ticker VARCHAR, payload VARCHAR, PRIMARY KEY (kind, ticker))""")
    return _con


# --- Control de frescura -----------------------------------------------------------
def last_update(kind: str, ticker: str):
    """Devuelve (updated_at, source) o (None, None)."""
    with _lock:
        row = _conn().execute("SELECT updated_at, source FROM updates WHERE kind=? AND ticker=?",
                              [kind, ticker]).fetchone()
    return (row[0], row[1]) if row else (None, None)


def _mark(con, kind, ticker, source):
    con.execute("INSERT OR REPLACE INTO updates VALUES (?, ?, ?, ?)", [kind, ticker, source, datetime.now()])


# --- Precios -----------------------------------------------------------------------
def save_prices(ticker: str, df: pd.DataFrame, source: str):
    out = df[PRICE_COLS].copy()
    out.index = pd.to_datetime(out.index).tz_localize(None) if getattr(out.index, "tz", None) else pd.to_datetime(out.index)
    out = out.reset_index(names="date")
    out.insert(0, "ticker", ticker)
    out.columns = ["ticker", "date", "open", "high", "low", "close", "volume"]
    out["date"] = out["date"].dt.date
    out = out.dropna(subset=["close"]).drop_duplicates(subset=["date"], keep="last")
    with _lock:
        con = _conn()
        con.execute("BEGIN")
        try:
            con.execute("DELETE FROM prices WHERE ticker=?", [ticker])
            con.register("_tmp_prices", out)
            con.execute("INSERT INTO prices SELECT * FROM _tmp_prices")
            con.unregister("_tmp_prices")
            _mark(con, "prices", ticker, source)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise


def load_prices(ticker: str) -> pd.DataFrame:
    with _lock:
        df = _conn().execute(
            "SELECT date, open, high, low, close, volume FROM prices WHERE ticker=? ORDER BY date",
            [ticker]).df()
    if df.empty:
        return pd.DataFrame(columns=PRICE_COLS)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")
    df.columns = PRICE_COLS
    df.index.name = None
    return df


def load_closes(tickers: list[str]) -> pd.DataFrame:
    """Matriz de cierres: una columna por ticker."""
    if not tickers:
        return pd.DataFrame()
    with _lock:
        df = _conn().execute(
            f"SELECT ticker, date, close FROM prices WHERE ticker IN ({','.join('?' * len(tickers))})",
            list(tickers)).df()
    if df.empty:
        return pd.DataFrame()
    out = df.pivot(index="date", columns="ticker", values="close").sort_index()
    out.index = pd.to_datetime(out.index)
    out.index.name, out.columns.name = None, None
    return out


# --- Objetos JSON (info, estados, EPS) ---------------------------------------------
def save_blob(kind: str, ticker: str, payload, source: str):
    with _lock:
        con = _conn()
        con.execute("INSERT OR REPLACE INTO blobs VALUES (?, ?, ?)",
                    [kind, ticker, json.dumps(payload, default=str)])
        _mark(con, kind, ticker, source)


def load_blob(kind: str, ticker: str):
    with _lock:
        row = _conn().execute("SELECT payload FROM blobs WHERE kind=? AND ticker=?", [kind, ticker]).fetchone()
    return json.loads(row[0]) if row else None


def df_to_payload(df: pd.DataFrame | None):
    if df is None or df.empty:
        return None
    return df.to_json(orient="split", date_format="iso")


def payload_to_df(payload) -> pd.DataFrame | None:
    if not payload:
        return None
    from io import StringIO
    return pd.read_json(StringIO(payload), orient="split")
