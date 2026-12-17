"""Schémas Pydantic : ce que le LLM doit extraire, et ce que l'API renvoie.

Les schémas d'extraction (FicheChantier, FactureExtraite) sont passés tels quels à Gemini
comme `response_schema` : le modèle est obligé de répondre dans ce format.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TypeOuvrage = Literal["fenetre", "porte_fenetre", "baie_coulissante", "baie_galandage", "porte_entree",
                      "volet_roulant", "volet_battant", "dressing", "bibliotheque", "autre"]
Materiau = Literal["alu", "pvc", "bois", "inconnu"]
Motorisation = Literal["aucune", "electrique", "solaire", "inconnue"]
Usage = Literal["logement", "local_professionnel", "inconnu"]


# --------------------------------------------------------------------------- extraction : notes de chantier

class OuvrageExtrait(BaseModel):
    citation: str = Field(description="Passage exact des notes qui décrit cet ouvrage.")
    type_ouvrage: TypeOuvrage
    materiau: Materiau = "inconnu"
    vantaux: int | None = Field(None, description="Nombre de vantaux si indiqué (2v = 2).")
    largeur_cm: float | None = None
    hauteur_cm: float | None = None
    quantite: int = Field(1, description="Nombre d'ouvrages identiques.")
    motorisation: Motorisation = "inconnue"
    couleur: str | None = None
    particularite: str | None = Field(None, description="Forme cintrée, galandage, modèle 'comme chez le voisin'...")
    usage: Usage = Field("inconnu", description="Logement ou local professionnel pour CET ouvrage.")
    depose_ancien_dormant: bool | None = Field(
        None, description="true si les notes parlent de dépose / remplacement de l'ancienne menuiserie.")


class FicheChantier(BaseModel):
    client: str | None = None
    ville: str | None = None
    date_visite: str | None = None
    annee_construction: int | None = None
    logement_plus_de_2_ans: bool | None = Field(
        None, description="true si les notes l'indiquent (ex. 'maison 1978', 'TVA réduite'), sinon null.")
    etage: int | None = None
    ascenseur: bool | None = None
    acces_difficile: bool | None = None
    hyper_centre_ou_abf: bool | None = None
    budget_max_ttc: float | None = None
    delai_souhaite: str | None = None
    facturation: str | None = None
    ouvrages: list[OuvrageExtrait] = Field(default_factory=list)
    elements_reportes: list[str] = Field(default_factory=list, description="Ce que le client remet à plus tard.")
    questions_a_poser: list[str] = Field(
        default_factory=list, description="Informations manquantes ou ambiguës à demander à Bruno ou au client.")


# --------------------------------------------------------------------------- extraction : facture scannée

class LigneFacture(BaseModel):
    ref_fournisseur: str | None = None
    designation: str
    quantite: float
    prix_unitaire_ht: float


class FactureExtraite(BaseModel):
    fournisseur: str
    numero: str | None = None
    date: str | None = Field(None, description="Date de la facture au format JJ/MM/AAAA.")
    lignes: list[LigneFacture] = Field(default_factory=list)
    total_ht: float | None = None
    taux_tva_pct: float | None = None
    montant_tva: float | None = None
    total_ttc: float | None = None
    mentions_manuscrites: list[str] = Field(
        default_factory=list, description="Tampons ou annotations : 'PAYÉ', 'voir avoir', 'payé chq 12/03'...")


# --------------------------------------------------------------------------- API

class DemandePreDevis(BaseModel):
    notes: str = Field(..., min_length=5, description="Notes de chantier collées ou dictées.")


class CorrectionLigne(BaseModel):
    index: int
    ref_produit: str | None = None
    quantite: int | None = None
    prix_fourniture_unitaire_ht: float | None = None
    taux_tva: float | None = None
    supprimer: bool = False


class ValidationPreDevis(BaseModel):
    valide_par: str = Field(..., min_length=2)
    corrections: list[CorrectionLigne] = Field(default_factory=list)
    commentaire: str | None = None


class DemandeQuestion(BaseModel):
    question: str = Field(..., min_length=3)
