"""Cadena de proveedores en orden de prioridad. Se prueba el primero y, si falla, el siguiente."""
from .base import DataUnavailable, Provider
from .fmp import FMPProvider, api_key
from .yahoo import YahooProvider


def get_providers() -> list:
    chain = [YahooProvider()]
    key = api_key()
    if key:
        chain.append(FMPProvider(key))
    return chain


__all__ = ["DataUnavailable", "Provider", "get_providers"]
