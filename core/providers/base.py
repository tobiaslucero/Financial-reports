"""Contrato común de los proveedores de datos.

Para sumar una fuente nueva (Tiingo, EODHD, un broker…): crear un archivo en
core/providers/ con una clase que implemente estos métodos y agregarla en
core/providers/__init__.py. Las vistas no se tocan.

Un método que el proveedor no soporte lanza NotImplementedError y se pasa al siguiente.
"""
from typing import Protocol

import pandas as pd


class DataUnavailable(Exception):
    """El proveedor no devolvió datos (límite de pedidos, ticker inexistente, red…)."""


class ProviderBlocked(DataUnavailable):
    """El proveedor bloqueó las consultas (rate limit) y está en pausa: no reintentar."""


class Provider(Protocol):
    name: str

    def history(self, ticker: str) -> pd.DataFrame:
        """Historial diario completo. Índice fecha, columnas Open High Low Close Volume (ajustados)."""

    def history_many(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        """Igual que history pero para varios tickers en un solo pedido si se puede."""

    def info(self, ticker: str) -> dict:
        """Ficha y ratios. Claves con la nomenclatura de Yahoo (marketCap, trailingPE…)."""

    def statements(self, ticker: str) -> dict[str, pd.DataFrame]:
        """{'income': df, 'balance': df, 'cashflow': df} anuales; filas = partidas, columnas = fechas."""

    def eps(self, ticker: str) -> pd.DataFrame | None:
        """EPS trimestral reportado. Índice fecha, columna 'EPS'."""

    def fundamentals(self, ticker: str) -> dict[str, pd.DataFrame]:
        """{'q_income', 'q_cash', 'a_income', 'a_cash'}: estados trimestrales y anuales."""
