# Plataforma Financiera

## Instalar y correr
```
pip install -r requirements.txt
streamlit run Análisis_tickers.py
```

## Estructura
```
Análisis_tickers.py        punto de entrada y menú
core/
  data.py                  ÚNICO acceso a datos para las vistas (caché + proveedores)
  store.py                 base local DuckDB en data/market.duckdb
  providers/               fuentes de datos con interfaz común
    yahoo.py               principal (gratis)
    fmp.py                 respaldo opcional (Financial Modeling Prep)
  indicators.py            indicadores técnicos
  style.py                 tema visual, tarjetas y estilo de gráficos
views/                     una página por archivo
.streamlit/config.toml     tema oscuro
```

## Cómo funcionan los datos
1. La vista pide un dato a `core/data.py`.
2. Si está guardado y vigente en DuckDB, se lee local (sin tocar Yahoo).
3. Si venció, se pide al primer proveedor; si falla, al siguiente.
4. Si todos fallan, se muestra lo último guardado con un aviso.

Vigencia (`TTL` en `core/data.py`): precios 1 h, ficha 12 h, EPS 1 día, estados 7 días.

## Activar el respaldo FMP (opcional)
Crear `.streamlit/secrets.toml` con:
```
FMP_API_KEY = "tu_clave"
```
La clave gratis se saca en financialmodelingprep.com (sin tarjeta).

## Agregar una página
Crear `views/nueva.py` y sumar una línea en `Análisis_tickers.py`.
