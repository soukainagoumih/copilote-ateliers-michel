"""Étape 1 du chargement : transformer le référentiel Excel en noeuds et relations.

Pur Python, sans Neo4j : on peut donc tout tester sans base.
La lecture du fichier Excel est celle du module agent (agent.referentiel.charger_excel),
pour que le graphe et l'agent lisent exactement les mêmes valeurs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from agent.referentiel import Referentiel, charger_excel, normaliser
from agent.regles import lire_seuil

from .ontologie import TYPES_OUVRAGE, TYPES_PAR_REGLE

DOSSIER = Path(__file__).resolve().parent
FICHIER_FOURNISSEURS_FACTURES = DOSSIER / "fournisseurs_factures.json"


def id_accord(fournisseur: str) -> str:
    """'Somfy / Bubendorff' -> 'ACCORD-SOMFY-BUBENDORFF' (identifiant stable)."""
    return "ACCORD-" + re.sub(r"[^A-Z0-9]+", "-", normaliser(fournisseur).upper()).strip("-")


def type_regle(code: str) -> str:
    if code.startswith("RGE-"):
        return "eligibilite_rge"
    if code.startswith("MAJ-"):
        return "majoration"
    return "tva"


def grandeur_thermique(code: str, seuil: str) -> str | None:
    """Quelle grandeur le seuil compare : Uw (fenêtres, baies), Ud (portes), Delta R (volets)."""
    if not code.startswith("RGE-"):
        return None
    s = normaliser(seuil)
    if "delta r" in s:
        return "delta_r"
    if s.startswith("ud"):
        return "ud"
    return "uw"


def lire_fournisseurs_factures(chemin: Path = FICHIER_FOURNISSEURS_FACTURES) -> list[dict]:
    return json.loads(Path(chemin).read_text("utf-8"))["fournisseurs"]


def construire(ref: Referentiel, fournisseurs_factures: list[dict]) -> dict:
    """Renvoie toutes les données à écrire dans le graphe, prêtes pour UNWIND."""
    fournisseurs: dict[str, dict] = {}

    def ajouter_fournisseur(nom: str, dans_referentiel: bool, source: str):
        if nom and nom not in fournisseurs:
            fournisseurs[nom] = {"nom": nom, "nom_normalise": normaliser(nom),
                                 "dans_referentiel": dans_referentiel, "source": source}

    produits = []
    for p in ref.produits:
        ajouter_fournisseur(p.fournisseur, True, "référentiel Excel · Grille_Tarifs_Fournisseurs")
        props = {k: v for k, v in p.en_dict().items() if v is not None}
        produits.append({"props": props, "fournisseur": p.fournisseur,
                         "categorie": p.categorie, "type_ouvrage": p.type_ouvrage})

    regles = []
    for r in ref.regles:
        props = {k: v for k, v in r.en_dict().items() if v is not None}
        props["type"] = type_regle(r.code)
        seuil = lire_seuil(r)
        if seuil and props["type"] == "eligibilite_rge":
            props["seuil_operateur"], props["seuil_valeur"] = seuil
            props["grandeur"] = grandeur_thermique(r.code, r.seuil)
        regles.append({"props": props, "types": TYPES_PAR_REGLE.get(r.code, [])})

    accords = []
    for a in ref.accords:
        ajouter_fournisseur(a.fournisseur, True, "référentiel Excel · Accords_Fournisseurs")
        accords.append({"props": {"id": id_accord(a.fournisseur), "fournisseur": a.fournisseur,
                                  "actif": a.actif, "remise_pct": a.remise_pct, "note": a.note},
                        "date_fin": a.date_fin.isoformat() if a.date_fin else None,
                        "fournisseur": a.fournisseur})

    alias = []
    for f in fournisseurs_factures:
        ajouter_fournisseur(f["nom"], False, "factures scannées")
        if f.get("alias_de"):
            if f["alias_de"] not in fournisseurs or not fournisseurs[f["alias_de"]]["dans_referentiel"]:
                raise ValueError(f"alias_de inconnu pour {f['nom']} : {f['alias_de']!r} "
                                 "n'est pas un fournisseur du référentiel")
            alias.append({"nom": f["nom"], "alias_de": f["alias_de"]})

    return {
        "fournisseurs": list(fournisseurs.values()),
        "categories": sorted({p.categorie for p in ref.produits if p.categorie}),
        "types": list(TYPES_OUVRAGE),
        "produits": produits,
        "regles": regles,
        "accords": accords,
        "alias": alias,
    }


def depuis_excel(chemin: str | Path | None = None) -> dict:
    return construire(charger_excel(chemin), lire_fournisseurs_factures())
