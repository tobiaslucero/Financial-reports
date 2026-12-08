"""Cadena de proveedores en orden de prioridad. Se prueba el primero y, si falla, el siguiente."""
from .base import DataUnavailable, Provider, ProviderBlocked
from .fmp import FMPProvider, api_key
from .yahoo import YahooProvider, blocked_until


def get_providers() -> list:
    chain = [YahooProvider()]
    key = api_key()
    if key:
        chain.append(FMPProvider(key))
    return chain


def status() -> dict:
    """Estado de los proveedores, para mostrar en la interfaz."""
    return {"yahoo_paused_until": blocked_until(), "fmp_enabled": bool(api_key())}


__all__ = ["DataUnavailable", "Provider", "ProviderBlocked", "get_providers", "status"]
