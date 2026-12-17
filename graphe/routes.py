"""Routes FastAPI du graphe. À brancher dans l'application principale :

    from graphe.routes import router as graphe_router
    app.include_router(graphe_router)
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from . import requetes
from .chargement import resume
from .connexion import Graphe, GrapheIndisponible

router = APIRouter(prefix="/graphe", tags=["graphe (Neo4j)"])


@lru_cache(maxsize=1)
def _graphe_partage() -> Graphe:
    return Graphe.depuis_env()


def get_graphe() -> Graphe:
    try:
        return _graphe_partage()
    except GrapheIndisponible as e:
        raise HTTPException(503, str(e)) from e


def _ou_404(valeur, quoi: str):
    if valeur is None:
        raise HTTPException(404, f"{quoi} introuvable dans le graphe")
    return valeur


@router.get("/sante")
def sante(graphe: Graphe = Depends(get_graphe)):
    """Nombre de noeuds et de relations : vérifie que le graphe est chargé."""
    return resume(graphe)


@router.get("/produits/{ref}/regles")
def regles_produit(ref: str, graphe: Graphe = Depends(get_graphe)):
    return _ou_404(requetes.regles_produit(graphe, ref), f"Produit {ref}")


@router.get("/produits/{ref}/prix")
def prix_produit(ref: str, aujourd_hui: date | None = None, graphe: Graphe = Depends(get_graphe)):
    return _ou_404(requetes.prix_produit(graphe, ref, aujourd_hui), f"Produit {ref}")


@router.get("/regles/majorations")
def majorations(graphe: Graphe = Depends(get_graphe)):
    return requetes.majorations(graphe)


@router.get("/regles/{code}")
def regle(code: str, graphe: Graphe = Depends(get_graphe)):
    return _ou_404(requetes.regle(graphe, code), f"Règle {code}")


@router.get("/alertes/accords")
def alertes_accords(aujourd_hui: date | None = None, preavis_jours: int = 30,
                    graphe: Graphe = Depends(get_graphe)):
    return requetes.alertes_accords(graphe, aujourd_hui, preavis_jours)


@router.get("/fournisseurs")
def fournisseurs(graphe: Graphe = Depends(get_graphe)):
    return requetes.fournisseurs(graphe)


@router.get("/fournisseurs/resoudre")
def resoudre_fournisseur(nom: str, graphe: Graphe = Depends(get_graphe)):
    return requetes.resoudre_fournisseur(graphe, nom)
