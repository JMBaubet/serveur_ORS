"""Timestamps uniformes hermes (format T57-H)."""
from datetime import datetime, timezone


def utcnow_iso() -> str:
    """Retourne l'instant courant au format `YYYY-MM-DDTHH:MM:SSZ`."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

