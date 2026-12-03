"""Gráficos reutilizables entre vistas."""
import math

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.style import COLORS, style_fig

METRIC_BAR = "#0AAC23"     # flujos (EPS, FCF por acción…) en barras
METRIC_LINE = "#E76624"    # múltiplos (P/E, P/FCF…) en línea


def cagr_text(s: pd.Series) -> str:
    s = s.dropna()
    if len(s) < 2 or s.iloc[0] <= 0 or s.iloc[-1] <= 0:
        return ""
    years = (s.index[-1] - s.index[0]).days / 365.25
    total = s.iloc[-1] / s.iloc[0] - 1
    if years < 1:
        return f" (var. {total:+.1%})"
    return f" (var. {total:+.0%} · CAGR {(1 + total) ** (1 / years) - 1:.1%})"


def _fmt(v, unit):
    if unit == "%":
        return f"{v:.1%}"
    if unit == "x":
        return f"{v:.1f}x"
    return f"{v:,.2f}"


def overlay_chart(price: pd.Series, metric: pd.Series, name: str, kind: str = "bar",
                  unit: str = "$", height: int = 460):
    """Precio (línea, eje derecho) superpuesto a una métrica (barras o línea, eje izquierdo)."""
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    metric = metric.dropna()

    if kind == "bar":
        step = max(1, math.ceil(len(metric) / 24))  # etiquetas selectivas si hay muchas barras
        labels = [_fmt(v, unit) if (i % step == 0 or i == len(metric) - 1) else ""
                  for i, v in enumerate(metric.values)]
        colors = [METRIC_BAR if v >= 0 else COLORS["down"] for v in metric.values]
        fig.add_trace(go.Bar(x=metric.index, y=metric.values, name=name + cagr_text(metric),
                             marker_color=colors, opacity=0.85, text=labels, textposition="outside",
                             textfont=dict(size=10, color=COLORS["muted"]), cliponaxis=False,
                             hovertemplate="%{y:,.2f}<extra>" + name + "</extra>"), secondary_y=False)
        mcol = METRIC_BAR
    else:
        fig.add_trace(go.Scatter(x=metric.index, y=metric.values, name=name, line=dict(color=METRIC_LINE, width=1.8),
                                 hovertemplate="%{y:,.2f}<extra>" + name + "</extra>"), secondary_y=False)
        mcol = METRIC_LINE
        if unit == "x" and len(metric) > 20:  # referencia: mediana del período (robusta a picos)
            med = metric.median()
            fig.add_hline(y=med, line_dash="dot", line_width=1, line_color=METRIC_LINE, opacity=0.6,
                          annotation_text=f"Mediana {med:.1f}x", annotation_position="top left",
                          annotation_font=dict(size=10, color=COLORS["muted"]))
            # Con ganancias cerca de cero el múltiplo explota: se recorta la escala al percentil 97
            hi = metric.quantile(0.97)
            if metric.max() > hi * 1.5:
                y_range = [max(0, metric.min() * 0.9), hi * 1.25]
                fig.update_yaxes(range=y_range, secondary_y=False)
                fig.add_annotation(xref="paper", yref="paper", x=0, y=1.02, showarrow=False, xanchor="left",
                                   text="Escala recortada: hay picos fuera del gráfico (ganancias cercanas a cero)",
                                   font=dict(size=10, color=COLORS["muted"]))

    fig.add_trace(go.Scatter(x=price.index, y=price.values, name="Precio" + cagr_text(price),
                             line=dict(color=COLORS["blue"], width=1.6),
                             hovertemplate="$%{y:,.2f}<extra>Precio</extra>"), secondary_y=True)

    style_fig(fig, height)
    # Etiquetas con el último valor de cada serie, a la derecha del dato
    x0, x1 = price.index.min(), price.index.max()
    pad = (x1 - x0) * 0.12
    fig.update_xaxes(range=[x0, x1 + pad])
    # (dos columnas de etiquetas para que no se pisen cuando los valores quedan a la misma altura)
    for val, col, yref, txt, shift in ((price.iloc[-1], COLORS["blue"], "y2", f"{price.iloc[-1]:,.2f}", 6),
                                       (metric.iloc[-1], mcol, "y", _fmt(metric.iloc[-1], unit), 66)):
        fig.add_annotation(x=x1, y=val, xref="x", yref=yref, text=txt, showarrow=False, xanchor="left",
                           xshift=shift, bgcolor=col, font=dict(color="#FFFFFF", size=11), borderpad=3)

    fig.update_yaxes(title_text=name, secondary_y=False,
                     ticksuffix="x" if unit == "x" else "", tickformat=".0%" if unit == "%" else None)
    fig.update_yaxes(title_text="Precio (USD)", secondary_y=True, showgrid=False, tickmode="auto")
    fig.update_layout(legend=dict(y=-0.12, orientation="h"), margin=dict(t=20, b=40), bargap=0.35)
    return fig
