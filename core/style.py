"""Tema visual de la plataforma: colores, CSS, tarjetas de métricas y estilo de gráficos.

Para cambiar la identidad visual se tocan solo COLORS / PALETTE; el resto lee de acá.
"""
from html import escape

import streamlit as st

# Superficies y tintas (tema oscuro tipo terminal)
COLORS = {
    "bg": "#0F1113", "card": "#191919", "card_hi": "#202124", "border": "#2A2C30",
    "text": "#EFEFEF", "muted": "#9C9C9C",
    "accent": "#338CED",           # acento de interfaz (azul)
    "up": "#0AAC23", "down": "#EB6263",
    "blue": "#338CED", "orange": "#E76624", "violet": "#9887EF",
    "neutral": "#383838",           # punto medio de escalas divergentes
}
# Estados (se usan siempre con ícono + texto, nunca solo color)
STATUS = {"good": "#0AAC23", "warning": "#FBB315", "bad": "#DC3C3D", "na": "#6B6B6B"}

# Paleta categórica validada para fondo oscuro, en orden fijo (no reordenar).
PALETTE = ["#338CED", "#E76624", "#00A888", "#D28E05", "#E24D8B", "#0AAC23", "#9887EF", "#EB6263"]

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, .stApp {{ font-family: 'Inter', sans-serif; }}
.stApp {{ background: {COLORS['bg']}; }}
h1, h2, h3 {{ font-family: 'Inter', sans-serif !important; font-weight: 600 !important;
             letter-spacing: -0.015em; color: {COLORS['text']}; }}
h3 {{ font-size: 1.15rem !important; margin-top: 1.6rem !important; }}
.block-container {{ padding-top: 2rem; max-width: 1320px; }}
#MainMenu, footer {{ visibility: hidden; }}

/* Encabezado de página */
.hero-title {{ font-size: 1.9rem; font-weight: 700; letter-spacing: -0.02em; color: {COLORS['text']}; margin: 0; }}
.hero-sub {{ color: {COLORS['muted']}; font-size: .95rem; margin: .2rem 0 1.4rem 0; }}

/* Bloque de cotización */
.quote {{ display: flex; align-items: flex-end; gap: 28px; flex-wrap: wrap; margin: .3rem 0 1.2rem 0; }}
.quote-name {{ font-size: 1.5rem; font-weight: 600; color: {COLORS['text']}; }}
.quote-tk {{ color: {COLORS['muted']}; font-weight: 500; margin-left: .4rem; }}
.chips {{ margin-top: .35rem; display: flex; gap: 6px; flex-wrap: wrap; }}
.chip {{ font-size: .75rem; color: {COLORS['muted']}; border: 1px solid {COLORS['border']};
         border-radius: 999px; padding: 2px 10px; }}
.quote-px {{ font-family: 'JetBrains Mono', monospace; font-size: 2.2rem; font-weight: 500; color: {COLORS['text']}; line-height: 1; }}
.quote-chg {{ font-family: 'JetBrains Mono', monospace; font-size: 1rem; margin-left: .6rem; }}
.range {{ min-width: 240px; }}
.range-lbl {{ font-size: .72rem; color: {COLORS['muted']}; display: flex; justify-content: space-between; }}
.range-bar {{ position: relative; height: 6px; border-radius: 3px; background: {COLORS['border']}; margin: 5px 0; }}
.range-dot {{ position: absolute; top: -3px; width: 12px; height: 12px; border-radius: 50%;
             background: {COLORS['accent']}; border: 2px solid {COLORS['bg']}; transform: translateX(-50%); }}

/* Tarjetas de métricas */
.kgrid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; margin-bottom: .6rem; }}
.kcard {{ background: {COLORS['card']}; border: 1px solid {COLORS['border']}; border-radius: 12px;
         padding: 12px 14px; position: relative; }}
.kcard:hover {{ background: {COLORS['card_hi']}; }}
.klabel {{ font-size: .78rem; color: {COLORS['muted']}; display: flex; justify-content: space-between; gap: 6px; }}
.khelp {{ cursor: help; border: 1px solid {COLORS['border']}; border-radius: 50%; width: 16px; height: 16px;
         font-size: .65rem; display: inline-flex; align-items: center; justify-content: center; flex: none; }}
.kvalue {{ font-family: 'JetBrains Mono', monospace; font-size: 1.35rem; font-weight: 500;
          color: {COLORS['text']}; margin: 4px 0 2px 0; }}
.ktone {{ font-size: .72rem; font-weight: 500; }}

/* Widgets nativos */
[data-testid="stMetric"] {{ background: {COLORS['card']}; border: 1px solid {COLORS['border']};
                           border-radius: 12px; padding: 12px 16px; }}
[data-testid="stMetricLabel"] {{ color: {COLORS['muted']}; }}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{
    font-family: 'JetBrains Mono', monospace !important; font-size: 1.35rem !important; font-weight: 500 !important;
    white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 1px solid {COLORS['border']}; }}
.stTabs [data-baseweb="tab"] {{ padding: 8px 14px; }}
.stTabs [aria-selected="true"] {{ color: {COLORS['accent']} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {COLORS['accent']}; }}
[data-testid="stExpander"] {{ border: 1px solid {COLORS['border']}; border-radius: 12px; background: {COLORS['card']}; }}
hr {{ border-color: {COLORS['border']}; }}
.src {{ font-size: .75rem; color: {COLORS['muted']}; }}
</style>"""


def inject_css():
    st.markdown(_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = ""):
    st.markdown(f'<div class="hero-title">{escape(title)}</div><div class="hero-sub">{escape(subtitle)}</div>',
                unsafe_allow_html=True)


# --- Tarjetas con semáforo -------------------------------------------------------
_TONE = {
    "good": ("▲", "Favorable", STATUS["good"]),
    "warn": ("●", "Neutral", STATUS["warning"]),
    "bad": ("▼", "Exigente", STATUS["bad"]),
}


def card_html(label: str, value: str, tone: str | None = None, help_: str = "") -> str:
    tip = f'<span class="khelp" title="{escape(help_)}">?</span>' if help_ else ""
    tone_html = ""
    if tone in _TONE:
        icon, txt, col = _TONE[tone]
        tone_html = f'<div class="ktone" style="color:{col}">{icon} {txt}</div>'
    else:
        tone_html = f'<div class="ktone" style="color:{STATUS["na"]}">&nbsp;</div>'
    return (f'<div class="kcard"><div class="klabel"><span>{escape(label)}</span>{tip}</div>'
            f'<div class="kvalue">{escape(value)}</div>{tone_html}</div>')


def card_grid(cards: list[str]):
    st.markdown(f'<div class="kgrid">{"".join(cards)}</div>', unsafe_allow_html=True)


# --- Gráficos ---------------------------------------------------------------------
def style_fig(fig, height=450):
    fig.update_layout(
        template="plotly_dark", height=height,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color=COLORS["text"], size=12),
        colorway=PALETTE, margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h", y=1.06, x=0, bgcolor="rgba(0,0,0,0)"),
        hovermode="x unified",
        hoverlabel=dict(bgcolor=COLORS["card_hi"], bordercolor=COLORS["border"], font_color=COLORS["text"]),
    )
    fig.update_xaxes(showgrid=False, linecolor=COLORS["border"], zeroline=False)
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.06)", linecolor=COLORS["border"], zeroline=False)
    return fig


def show_fig(fig, **kw):
    """st.plotly_chart con theme=None para que Streamlit no pise nuestro estilo."""
    st.plotly_chart(fig, theme=None, config={"displaylogo": False}, **kw)
