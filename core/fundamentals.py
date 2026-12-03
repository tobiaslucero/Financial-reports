"""Series fundamentales LTM (últimos 12 meses) y múltiplos diarios contra el precio.

Con Yahoo gratis la profundidad es limitada: EPS reportado ~15 años, pero ventas, FCF
y acciones solo ~4 años anuales + ~5 trimestres. Para más historia hace falta otra fuente.
"""
import numpy as np
import pandas as pd


def _empty() -> pd.Series:
    """Serie vacía con índice de fechas (una vacía común trae RangeIndex y no se compara con fechas)."""
    return pd.Series(dtype=float, index=pd.DatetimeIndex([]))


def _to_dates(idx) -> pd.DatetimeIndex:
    """Fechas sin zona horaria desde lo que venga: Timestamps, texto ISO o milisegundos."""
    idx = pd.Index(idx)
    if pd.api.types.is_numeric_dtype(idx):
        out = pd.to_datetime(idx, unit="ms", errors="coerce", utc=True)
    else:
        out = pd.to_datetime(idx.astype(str), format="mixed", errors="coerce", utc=True)
    return out.tz_convert(None)


def _pick(df, names) -> pd.Series:
    """Primera fila disponible de un estado de Yahoo, como serie por fecha de cierre."""
    if df is None or df.empty:
        return _empty()
    for n in names:
        if n in df.index:
            row = df.loc[n]
            if isinstance(row, pd.DataFrame):  # fila duplicada: quedarse con la primera
                row = row.iloc[0]
            s = pd.Series(pd.to_numeric(row.values, errors="coerce"), index=_to_dates(row.index))
            s = s[s.index.notna()].dropna()
            return s[~s.index.duplicated()].sort_index()
    return _empty()


def _rolling_ltm(q: pd.Series) -> pd.Series:
    """Suma móvil de 4 trimestres, solo si son consecutivos (span de ~9 meses)."""
    if len(q) < 4:
        return _empty()
    q = q.sort_index()
    roll = q.rolling(4).sum()
    span = q.index.to_series().diff(3).dt.days
    roll[(span > 320) | span.isna()] = np.nan
    return roll.dropna()


def ttm(q: pd.Series, a: pd.Series) -> pd.Series:
    """LTM trimestral donde hay 4 trimestres seguidos; antes de eso, el dato anual."""
    out = _rolling_ltm(q)
    if len(a) and len(out) == 0:
        return a.sort_index()
    if len(a):
        first = out.index.min() if len(out) else pd.Timestamp.max
        out = pd.concat([a[a.index < first], out])
    return out.sort_index()


def level(q: pd.Series, a: pd.Series) -> pd.Series:
    """Variable de stock (ej. acciones): anual para lo viejo, trimestral para lo reciente."""
    if q.empty or a.empty:
        return (a if q.empty else q).sort_index()
    first = q.index.min() if len(q) else pd.Timestamp.max
    return pd.concat([a[a.index < first], q]).sort_index()


def asof(s: pd.Series, index) -> pd.Series:
    """Último valor conocido de s en cada fecha de index (sin mirar al futuro)."""
    if s.empty:
        return pd.Series(np.nan, index=index)
    full = s.reindex(s.index.union(index)).sort_index().ffill()
    return full.reindex(index)


class Fundamentals:
    def __init__(self, raw: dict):
        qi, qc, ai, ac = (raw.get(k) for k in ("q_income", "q_cash", "a_income", "a_cash"))

        # EPS LTM: preferimos el EPS reportado (fecha de reporte, historia larga)
        eps = raw.get("eps")
        self.eps_ltm = _rolling_ltm(eps["EPS"].astype(float)) if eps is not None and not eps.empty else _empty()
        if self.eps_ltm.empty:
            self.eps_ltm = ttm(_pick(qi, ["Diluted EPS", "Basic EPS"]), _pick(ai, ["Diluted EPS", "Basic EPS"]))

        self.revenue = ttm(_pick(qi, ["Total Revenue", "Operating Revenue"]), _pick(ai, ["Total Revenue", "Operating Revenue"]))
        self.net_income = ttm(_pick(qi, ["Net Income", "Net Income Common Stockholders"]),
                              _pick(ai, ["Net Income", "Net Income Common Stockholders"]))
        fcf_q, fcf_a = _pick(qc, ["Free Cash Flow"]), _pick(ac, ["Free Cash Flow"])
        if fcf_q.empty and fcf_a.empty:  # FCF = flujo operativo + capex (capex viene negativo)
            fcf_q = _pick(qc, ["Operating Cash Flow"]).add(_pick(qc, ["Capital Expenditure"]), fill_value=0)
            fcf_a = _pick(ac, ["Operating Cash Flow"]).add(_pick(ac, ["Capital Expenditure"]), fill_value=0)
        self.fcf = ttm(fcf_q, fcf_a)
        self.shares = level(_pick(qi, ["Diluted Average Shares", "Basic Average Shares"]),
                            _pick(ai, ["Diluted Average Shares", "Basic Average Shares"]))

    # --- Derivadas ------------------------------------------------------------------
    def per_share(self, s: pd.Series) -> pd.Series:
        if s.empty or self.shares.empty:
            return _empty()
        sh = asof(self.shares, s.index).bfill()
        return (s / sh).dropna()

    @staticmethod
    def margin(num: pd.Series, den: pd.Series) -> pd.Series:
        idx = num.index.intersection(den.index)
        return (num[idx] / den[idx]).replace([np.inf, -np.inf], np.nan).dropna()

    @staticmethod
    def multiple(per_share: pd.Series, price: pd.Series) -> pd.Series:
        """Múltiplo diario: precio / último dato LTM conocido. Negativo o cero → sin dato."""
        v = asof(per_share, price.index)
        out = price / v
        out[(v <= 0) | v.isna()] = np.nan
        return out.dropna()