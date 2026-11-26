"""Dépendance d'authentification admin (T55).

Toutes les routes admin (POST/PUT/DELETE /regions, GET /geofabrik/regions)
exigent le header `X-Admin-Token`, comparé en temps constant au token
`ADMIN_TOKEN` de /etc/hermes/hermes.conf.
"""
import hmac

from fastapi import Header, HTTPException

from . import config


def require_admin(x_admin_token: str | None = Header(None, alias="X-Admin-Token")) -> None:
    """Dépendance FastAPI : refuse si le token admin est absent ou invalide.

    - Si ADMIN_TOKEN n'est pas configuré côté serveur → 500 (erreur de config)
    - Si header absent ou invalide → 401 "X-Admin-Token absent ou invalide"
    - Sinon → None (succès)
    """
    if not config.ADMIN_TOKEN:
        raise HTTPException(500, "ADMIN_TOKEN non configuré côté serveur")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, config.ADMIN_TOKEN):
        raise HTTPException(401, "X-Admin-Token absent ou invalide")
