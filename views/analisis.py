import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from html import escape
from plotly.subplots import make_subplots

from core.charts import overlay_chart
from core.data import (DataUnavailable, get_fundamentals, get_history, get_info, get_statements,
                       provider_notice, slice_period)
from core.fundamentals import Fundamentals
from core.indicators import bollinger, drawdown, macd, rsi, sma
from core.style import COLORS, STATUS, card_grid, card_html, page_header, show_fig, style_fig


# --- Formateadores ------------------------------------------------------------------
def _ok(v):
    return isinstance(v, (int, float)) and v == v  # descarta None y NaN

def num(v, d=2):
    return f"{v:,.{d}f}" if _ok(v) else "N/D"

def mult(v):
    return f"{v:,.2f}x" if _ok(v) else "N/D"

def pct(v):
    return f"{v * 100:.2f}%" if _ok(v) else "N/D"

def big(v):
    if not _ok(v):
        return "N/D"
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(v) >= div:
            return f"${v / div:,.2f}{suf}"
    return f"${v:,.0f}"


def add_derived(info: dict) -> dict:
    """Ratios que yfinance no da directo (o da en otra escala) y se calculan acá."""
    d = dict(info)
    price = d.get("currentPrice") or d.get("regularMarketPrice")
    mcap, fcf, ebitda = d.get("marketCap"), d.get("freeCashflow"), d.get("ebitda")
    if mcap and _ok(fcf):
        d["fcfYield"] = fcf / mcap
    if _ok(ebitda) and ebitda > 0 and _ok(d.get("totalDebt")) and _ok(d.get("totalCash")):
        d["netDebtToEbitda"] = (d["totalDebt"] - d["totalCash"]) / ebitda
    if price and _ok(d.get("dividendRate")):
        d["divYield"] = d["dividendRate"] / price
    if _ok(d.get("debtToEquity")):          # Yahoo lo da en %: 150 = 1,5x
        d["debtToEquityX"] = d["debtToEquity"] / 100
    if not _ok(d.get("pegRatio")) and _ok(d.get("trailingPegRatio")):
        d["pegRatio"] = d["trailingPegRatio"]
    tgt = d.get("targetMeanPrice")
    if price and _ok(tgt):
        d["targetUpside"] = tgt / price - 1
    return d


# --- Ratios con semáforo -------------------------------------------------------------
# Regla: ("low", bueno_si_<=, malo_si_>=)  → menor es mejor (negativos = malo)
#        ("high", bueno_si_>=, malo_si_<=) → mayor es mejor
#        None                               → sin juicio (depende del contexto)
# Son umbrales genéricos de referencia; la Fase 3 los reemplaza por comparación con pares.
RATIOS = {
    "Valuación": [
        ("Trailing P/E", "trailingPE", num, "Precio / ganancias de los últimos 12 meses.", ("low", 15, 30)),
        ("Forward P/E", "forwardPE", num, "Precio / ganancias estimadas a 12 meses.", ("low", 15, 28)),
        ("PEG", "pegRatio", num, "P/E ajustado por crecimiento. < 1 suele indicar precio razonable.", ("low", 1, 2)),
        ("EV/EBITDA", "enterpriseToEbitda", mult, "Valor de la empresa (incluye deuda) sobre EBITDA.", ("low", 10, 20)),
        ("Price/Sales", "priceToSalesTrailing12Months", mult, "Precio sobre ventas. Útil con ganancias negativas.", ("low", 2, 8)),
        ("Price/Book", "priceToBook", mult, "Precio sobre valor contable.", ("low", 3, 8)),
        ("FCF Yield", "fcfYield", pct, "Flujo de caja libre sobre market cap.", ("high", 0.05, 0.02)),
        ("Beta", "beta", num, "Volatilidad relativa al mercado (1 = igual que el S&P 500).", None),
    ],
    "Rentabilidad": [
        ("ROE", "returnOnEquity", pct, "Retorno sobre el patrimonio neto.", ("high", 0.15, 0.05)),
        ("ROA", "returnOnAssets", pct, "Retorno sobre los activos.", ("high", 0.07, 0.02)),
        ("Margen bruto", "grossMargins", pct, "Ventas menos costo de lo vendido.", ("high", 0.40, 0.20)),
        ("Margen operativo", "operatingMargins", pct, "Lo que queda antes de intereses e impuestos.", ("high", 0.15, 0.05)),
        ("Margen neto", "profitMargins", pct, "Ganancia neta sobre ventas.", ("high", 0.10, 0.03)),
    ],
    "Crecimiento": [
        ("Crec. ventas (YoY)", "revenueGrowth", pct, "Variación interanual de las ventas del último trimestre.", ("high", 0.10, 0.0)),
        ("Crec. ganancias (YoY)", "earningsGrowth", pct, "Variación interanual de las ganancias del último trimestre.", ("high", 0.10, 0.0)),
        ("Upside analistas", "targetUpside", pct, "Precio objetivo promedio de analistas vs. precio actual.", ("high", 0.15, 0.0)),
    ],
    "Solidez y dividendos": [
        ("Deuda / Patrimonio", "debtToEquityX", mult, "Deuda total sobre patrimonio neto.", ("low", 0.5, 1.5)),
        ("Deuda neta / EBITDA", "netDebtToEbitda", mult, "Años de EBITDA para pagar la deuda neta. Negativo = más caja que deuda.", ("low", 1, 3)),
        ("Current ratio", "currentRatio", num, "Activo corriente / pasivo corriente.", ("high", 1.5, 1.0)),
        ("Quick ratio", "quickRatio", num, "Prueba ácida: liquidez sin inventarios.", ("high", 1.0, 0.7)),
        ("Dividend yield", "divYield", pct, "Dividendo anual sobre el precio.", None),
        ("Payout", "payoutRatio", pct, "Porción de las ganancias que se reparte como dividendo.", ("low", 0.6, 0.9)),
    ],
}
ALLOW_NEGATIVE = {"netDebtToEbitda"}  # para estos, un valor negativo es bueno


def tone(key, v, rule):
    if rule is None or not _ok(v):
        return None
    kind, good, bad = rule
    if kind == "low":
        if v < 0 and key not in ALLOW_NEGATIVE:
            return "bad"
        return "good" if v <= good else "bad" if v >= bad else "warn"
    return "good" if v >= good else "bad" if v <= bad else "warn"


TECH_OPTIONS = ["SMA 50", "SMA 200", "Bandas de Bollinger", "Volumen", "RSI (14)", "MACD", "Drawdown"]
PANEL_HEIGHT = {"price": 0.55, "Volumen": 0.15, "RSI (14)": 0.2, "MACD": 0.2, "Drawdown": 0.2}
PERIOD_OPTS = ["3mo", "6mo", "ytd", "1y", "2y", "5y", "10y", "max"]

# =====================================================================================
page_header("Análisis por ticker", "Fundamentales, técnico y estados financieros de cualquier acción.")

c_in, _ = st.columns([1, 3])
ticker = c_in.text_input("Ticker", value="ORCL", placeholder="ORCL, VIST, MSFT, NVDA…").upper().strip()
if not ticker:
    st.stop()

with st.spinner(f"Cargando {ticker}…"):
    try:
        info = add_derived(get_info(ticker))
    except DataUnavailable:
        st.error(f"No se encontró información para **{ticker}**. Revisá el ticker o probá en unos minutos (límite de Yahoo).")
        st.stop()
    try:
        full = get_history(ticker, "max")
    except DataUnavailable:
        full = pd.DataFrame()

if (notice := provider_notice()):
    st.info(notice, icon="⏸️")
if info.get("_stale") or full.attrs.get("stale"):
    st.warning("El proveedor no respondió: se muestran los últimos datos guardados.", icon="⚠️")

# --- Cotización -----------------------------------------------------------------------
price = info.get("currentPrice") or info.get("regularMarketPrice")
chg_html = ""
if len(full) >= 2:
    price = price or full["Close"].iloc[-1]
    prev = full["Close"].iloc[-2]
    last = full["Close"].iloc[-1]
    chg = last / prev - 1
    col = COLORS["up"] if chg >= 0 else COLORS["down"]
    arrow = "▲" if chg >= 0 else "▼"
    chg_html = f'<span class="quote-chg" style="color:{col}">{arrow} {last - prev:+,.2f} ({chg:+.2%})</span>'

range_html = ""
if len(full) > 20:
    yr = slice_period(full, "1y")
    lo, hi = yr["Low"].min(), yr["High"].max()
    pos = 0 if hi == lo else (full["Close"].iloc[-1] - lo) / (hi - lo) * 100
    range_html = (f'<div class="range"><div class="range-lbl"><span>Mín. 52s</span><span>Máx. 52s</span></div>'
                  f'<div class="range-bar"><div class="range-dot" style="left:{pos:.1f}%"></div></div>'
                  f'<div class="range-lbl"><span>{lo:,.2f}</span><span>{hi:,.2f}</span></div></div>')

chips = "".join(f'<span class="chip">{escape(str(v))}</span>'
                for v in (info.get("sector"), info.get("industry"), info.get("exchange"), info.get("currency")) if v)
name = escape(info.get("longName") or info.get("shortName") or ticker)
st.markdown(
    f'<div class="quote"><div><div class="quote-name">{name}<span class="quote-tk">{escape(ticker)}</span></div>'
    f'<div class="chips">{chips}</div></div>'
    f'<div><span class="quote-px">{num(price)}</span>{chg_html}</div>{range_html}</div>',
    unsafe_allow_html=True,
)

# --- Resumen -------------------------------------------------------------------------
ret_1y = dd_now = None
if len(full) > 20:
    yr = slice_period(full, "1y")["Close"]
    ret_1y = yr.iloc[-1] / yr.iloc[0] - 1
    dd_now = drawdown(full["Close"]).iloc[-1]
card_grid([
    card_html("Market cap", big(info.get("marketCap"))),
    card_html("Enterprise value", big(info.get("enterpriseValue"))),
    card_html("Volumen promedio", f'{info["averageVolume"]:,.0f}' if _ok(info.get("averageVolume")) else "N/D"),
    card_html("Rendimiento 1 año", pct(ret_1y), None if ret_1y is None else ("good" if ret_1y > 0 else "bad")),
    card_html("Distancia al máximo histórico", pct(dd_now), help_="Caída actual desde el máximo de todo el historial."),
    card_html("Precio objetivo analistas", num(info.get("targetMeanPrice")),
              help_=f"Promedio de {info.get('numberOfAnalystOpinions', 'N/D')} analistas."),
])

# --- Ratios --------------------------------------------------------------------------
st.subheader("Ratios clave")
for tab, items in zip(st.tabs(list(RATIOS)), RATIOS.values()):
    with tab:
        card_grid([card_html(lbl, fmt(info.get(key)), tone(key, info.get(key), rule), hlp)
                   for lbl, key, fmt, hlp, rule in items])
st.caption("▲ Favorable · ● Neutral · ▼ Exigente — umbrales genéricos de referencia; "
           "no reemplazan la comparación con la industria.")

# --- Técnico -------------------------------------------------------------------------
st.subheader("Análisis técnico")
if full.empty:
    st.info("No hay historial de precios para este activo (puede ser un límite temporal del proveedor).")
    st.stop()

ca, cb, cc = st.columns([1, 1, 4])
period = ca.selectbox("Período", PERIOD_OPTS, index=3)
candle = cb.selectbox("Velas", ["Auto", "Diarias", "Semanales"], index=0)
shown = cc.multiselect("Indicadores", TECH_OPTIONS, default=["SMA 50", "SMA 200", "Volumen", "RSI (14)"])

# Indicadores sobre todo el historial diario y después se recorta: la SMA 200 y el RSI
# ya están "calentados" desde el primer día visible.
full = full.copy()
close = full["Close"]
full["SMA50"], full["SMA200"] = sma(close, 50), sma(close, 200)
full["BB_low"], _, full["BB_up"] = bollinger(close)
full["RSI"] = rsi(close)
full["MACD"], full["MACD_sig"], full["MACD_hist"] = macd(close)
full["DD"] = drawdown(close)
df = slice_period(full, period)

weekly = candle == "Semanales" or (candle == "Auto" and period in ("5y", "10y", "max"))
if weekly:  # menos puntos = gráfico fluido; los indicadores diarios se muestrean al cierre de la semana
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    agg.update({c: "last" for c in df.columns if c not in agg})
    df = df.resample("W-FRI").agg(agg).dropna(subset=["Close"])

panels = ["price"] + [p for p in ("Volumen", "RSI (14)", "MACD", "Drawdown") if p in shown]
heights = [PANEL_HEIGHT[p] for p in panels]
fig = make_subplots(rows=len(panels), cols=1, shared_xaxes=True, vertical_spacing=0.025,
                    row_heights=[h / sum(heights) for h in heights])
row = {p: i + 1 for i, p in enumerate(panels)}

fig.add_trace(go.Candlestick(
    x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"], name="Precio",
    increasing=dict(line=dict(color=COLORS["up"], width=1), fillcolor=COLORS["up"]),
    decreasing=dict(line=dict(color=COLORS["down"], width=1), fillcolor=COLORS["down"]),
), row=1, col=1)
if "SMA 50" in shown:
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA50"], name="SMA 50", line=dict(color=COLORS["blue"], width=2)), row=1, col=1)
if "SMA 200" in shown:
    fig.add_trace(go.Scatter(x=df.index, y=df["SMA200"], name="SMA 200", line=dict(color=COLORS["orange"], width=2)), row=1, col=1)
if "Bandas de Bollinger" in shown:
    band = dict(color="rgba(152,135,239,0.7)", width=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["BB_up"], name="Bollinger", line=band), row=1, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["BB_low"], name="Bollinger inf.", line=band, showlegend=False,
                             fill="tonexty", fillcolor="rgba(152,135,239,0.08)"), row=1, col=1)

if "Volumen" in row:
    vcol = [COLORS["up"] if c >= o else COLORS["down"] for o, c in zip(df["Open"], df["Close"])]
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], name="Volumen", marker_color=vcol, opacity=0.55, showlegend=False),
                  row=row["Volumen"], col=1)
    fig.update_yaxes(title_text="Vol.", row=row["Volumen"], col=1)

if "RSI (14)" in row:
    r = row["RSI (14)"]
    fig.add_hrect(y0=30, y1=70, fillcolor="rgba(255,255,255,0.03)", line_width=0, row=r, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["RSI"], name="RSI", line=dict(color=COLORS["violet"], width=2), showlegend=False), row=r, col=1)
    for level in (30, 70):
        fig.add_hline(y=level, line_dash="dot", line_color=COLORS["muted"], line_width=1, row=r, col=1)
    fig.update_yaxes(title_text="RSI", range=[0, 100], tickvals=[30, 70], row=r, col=1)

if "MACD" in row:
    r = row["MACD"]
    hcol = [COLORS["up"] if v >= 0 else COLORS["down"] for v in df["MACD_hist"].fillna(0)]
    fig.add_trace(go.Bar(x=df.index, y=df["MACD_hist"], name="Histograma", marker_color=hcol, opacity=0.55, showlegend=False), row=r, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], name="MACD", line=dict(color=COLORS["blue"], width=2), showlegend=False), row=r, col=1)
    fig.add_trace(go.Scatter(x=df.index, y=df["MACD_sig"], name="Señal", line=dict(color=COLORS["orange"], width=2), showlegend=False), row=r, col=1)
    fig.update_yaxes(title_text="MACD", row=r, col=1)

if "Drawdown" in row:
    r = row["Drawdown"]
    fig.add_trace(go.Scatter(x=df.index, y=df["DD"] * 100, name="Drawdown", line=dict(color=COLORS["down"], width=1.5),
                             fill="tozeroy", fillcolor="rgba(235,98,99,0.12)", showlegend=False), row=r, col=1)
    fig.update_yaxes(title_text="DD %", ticksuffix="%", row=r, col=1)

style_fig(fig, 500 + 160 * (len(panels) - 1))
breaks = [dict(bounds=["sat", "mon"])]
if not weekly:  # además de fines de semana, saca feriados (días hábiles sin cotización)
    bdays = pd.bdate_range(df.index.min(), df.index.max())
    holidays = bdays.difference(df.index)
    if len(holidays):
        breaks.append(dict(values=holidays.strftime("%Y-%m-%d").tolist()))
fig.update_xaxes(rangeslider_visible=False, rangebreaks=breaks if not weekly else None)
show_fig(fig)
st.caption("RSI > 70 sugiere sobrecompra y < 30 sobreventa. MACD cruzando su señal hacia arriba marca momentum alcista. "
           "Son indicadores rezagados: dan contexto, no señales de compra por sí solos.")

# --- Precio vs fundamentales (superpuestos) ----------------------------------------
# Para sumar una métrica: (tipo de gráfico, función que arma la serie, unidad)
FUND_METRICS = {
    "EPS (LTM)": ("bar", lambda f, px: f.eps_ltm, "$"),
    "P/E (LTM)": ("line", lambda f, px: f.multiple(f.eps_ltm, px), "x"),
    "P/FCF (LTM)": ("line", lambda f, px: f.multiple(f.per_share(f.fcf), px), "x"),
    "P/S (LTM)": ("line", lambda f, px: f.multiple(f.per_share(f.revenue), px), "x"),
    "FCF por acción (LTM)": ("bar", lambda f, px: f.per_share(f.fcf), "$"),
    "Ventas por acción (LTM)": ("bar", lambda f, px: f.per_share(f.revenue), "$"),
    "Margen neto (LTM)": ("bar", lambda f, px: f.margin(f.net_income, f.revenue), "%"),
    "Margen FCF (LTM)": ("bar", lambda f, px: f.margin(f.fcf, f.revenue), "%"),
}

st.subheader("Precio vs fundamentales")
cf1, cf2 = st.columns([1, 5])
fperiod = cf1.selectbox("Período", ["2y", "5y", "10y", "max"], index=3, key="fund_period")
chosen = cf2.multiselect("Métricas", list(FUND_METRICS), default=["EPS (LTM)", "P/E (LTM)", "P/FCF (LTM)"])

fund = Fundamentals(get_fundamentals(ticker))
px_full = full["Close"]
for name in chosen:
    kind, fn, unit = FUND_METRICS[name]
    series = fn(fund, px_full)
    window = slice_period(px_full, fperiod)
    series = series[series.index >= window.index.min()] if not series.empty else series
    if series.dropna().empty:
        st.info(f"{name}: sin datos suficientes para este activo.")
        continue
    # La ventana arranca donde empiezan los datos de la métrica (como en Fiscal/Koyfin)
    window = window[window.index >= series.index.min() - pd.Timedelta(days=95)]
    show_fig(overlay_chart(window, series, name, kind, unit))
st.caption("LTM = suma de los últimos 4 trimestres. Los múltiplos se calculan cada día con el último dato reportado. "
           "Con Yahoo gratis, ventas y FCF cubren ~4–5 años; el EPS, bastante más.")

# --- Estados -------------------------------------------------------------------------
with st.expander("Estados financieros (millones de USD)"):
    stm = get_statements(ticker)
    tabs = st.tabs(["Resultados", "Balance", "Flujo de caja"])
    for tab, key in zip(tabs, ("income", "balance", "cashflow")):
        d = stm.get(key)
        if d is None or d.empty:
            tab.info("Sin datos.")
            continue
        d = d.copy()
        d.columns = [str(c)[:10] for c in d.columns]
        tab.dataframe((d / 1e6).round(1), column_config={c: st.column_config.NumberColumn(format="%.1f") for c in d.columns})

src, upd = info.get("_source"), info.get("_updated")
if src:
    st.markdown(f'<div class="src">Fuente: {escape(str(src))} · actualizado {pd.Timestamp(upd):%d/%m/%Y %H:%M}</div>',
                unsafe_allow_html=True)
