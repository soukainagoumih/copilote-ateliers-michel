"""Routes du module Données. À brancher dans l'API avec app.include_router(router)."""

from fastapi import APIRouter

from backend import requetes
from backend.base import connexion

router = APIRouter(tags=["données"])


@router.get("/dashboard")
def lire_dashboard():
    return requetes.dashboard(connexion())


@router.get("/alertes")
def lire_alertes():
    return requetes.alertes(connexion())
