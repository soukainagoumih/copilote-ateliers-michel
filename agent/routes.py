"""Routes FastAPI du module agent. À brancher dans l'application principale :

    from agent.routes import router as agent_router
    app.include_router(agent_router)
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from . import factures, pre_devis, questions
from .llm import LLMIndisponible
from .referentiel import RACINE, get_referentiel
from .schemas import DemandePreDevis, DemandeQuestion, ValidationPreDevis

router = APIRouter(prefix="/agent", tags=["agent (LLM)"])

DOSSIER_SCANS = RACINE / "data" / "3-Donnees-Ateliers-Michel-FICTIF" / "03-Factures-fournisseurs-scannees"
DOSSIER_NOTES = RACINE / "data" / "3-Donnees-Ateliers-Michel-FICTIF" / "05-Notes-de-chantier"
TAILLE_MAX_IMAGE = 8 * 1024 * 1024


def _llm_ou_503(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except LLMIndisponible as e:
        raise HTTPException(503, str(e)) from e


# ---------------------------------------------------------------- référentiel

@router.get("/referentiel/etat", summary="Origine et taille du référentiel utilisé")
def etat_referentiel():
    ref = get_referentiel()
    return {"origine": ref.origine, "fichier": Path(ref.fichier).name if ref.fichier else None, "produits": len(ref.produits),
            "regles": len(ref.regles), "accords": len(ref.accords)}


# ---------------------------------------------------------------- pré-devis

@router.post("/pre-devis", summary="Notes de chantier -> pré-devis chiffré (statut brouillon)")
def creer_pre_devis(demande: DemandePreDevis):
    return _llm_ou_503(pre_devis.generer_pre_devis, demande.notes)


@router.get("/pre-devis", summary="Liste des pré-devis")
def lister_pre_devis():
    return pre_devis.lister()


@router.get("/pre-devis/{devis_id}")
def lire_pre_devis(devis_id: str):
    d = pre_devis.charger(devis_id)
    if not d:
        raise HTTPException(404, "Pré-devis introuvable")
    return d


@router.post("/pre-devis/{devis_id}/valider", summary="Validation (et corrections) par Bruno")
def valider_pre_devis(devis_id: str, demande: ValidationPreDevis):
    d = pre_devis.charger(devis_id)
    if not d:
        raise HTTPException(404, "Pré-devis introuvable")
    try:
        return pre_devis.valider(d, demande)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/notes-exemples", summary="Notes de chantier fictives fournies (pour la démo)")
def notes_exemples():
    return [{"fichier": f.name, "notes": f.read_text("utf-8")} for f in sorted(DOSSIER_NOTES.glob("*.txt"))]


# ---------------------------------------------------------------- questions

@router.post("/questions", summary="Question au référentiel, réponse sourcée")
def poser_question(demande: DemandeQuestion):
    return _llm_ou_503(questions.repondre, demande.question)


# ---------------------------------------------------------------- factures

@router.post("/factures", summary="Lire une facture scannée (JPG/PNG) et la contrôler")
async def lire_facture(fichier: UploadFile = File(...)):
    if fichier.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(415, "Image JPG ou PNG attendue")
    contenu = await fichier.read()
    if len(contenu) > TAILLE_MAX_IMAGE:
        raise HTTPException(413, "Image trop lourde (8 Mo max)")
    return _llm_ou_503(factures.lire_facture, contenu, mime_type=fichier.content_type,
                       fichier=fichier.filename or "")


@router.get("/factures/exemples", summary="Factures scannées fictives fournies")
def factures_exemples():
    return sorted(f.name for f in DOSSIER_SCANS.glob("*.jpg"))


@router.post("/factures/exemples/{nom}", summary="Lire une des factures fournies (démo)")
def lire_facture_exemple(nom: str):
    chemin = (DOSSIER_SCANS / Path(nom).name)
    if not chemin.exists():
        raise HTTPException(404, "Facture introuvable")
    return _llm_ou_503(factures.lire_fichier, chemin)
