"""Règles métier de Bruno, en code (jamais confiées au LLM).

- choisir_produit : rapproche un ouvrage décrit (type, matériau, vantaux...) d'une référence catalogue ;
- determiner_tva  : applique RGE-FEN-01 ... TVA-NEUF-AGENC-06 avec les seuils lus dans le référentiel ;
- majorations     : MAJ-CHNT-DEPOSE-07, MAJ-CHNT-ACCES-08, MAJ-CHNT-CENTRE-09 ;
- chiffrer_ligne  : prix de vente catalogue + pose (heures x taux x majorations).

Chaque décision renvoie sa justification et le code de la règle utilisée, pour être citée.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .referentiel import Produit, Referentiel, Regle

# Type d'ouvrage -> règle RGE candidate. Le seuil vient du référentiel, pas d'ici.
REGLE_RGE_PAR_TYPE = {
    "fenetre": "RGE-FEN-01",
    "porte_fenetre": "RGE-FEN-01",
    "baie_coulissante": "RGE-BAIE-02",
    "baie_galandage": "RGE-BAIE-02",
    "porte_entree": "RGE-PORTE-03",
    "volet_roulant": "RGE-VOLET-04",
    "volet_battant": "RGE-VOLET-04",
}
REGLE_RENO = "TVA-RENO-STD-05"
REGLE_TAUX_NORMAL = "TVA-NEUF-AGENC-06"
TYPES_AGENCEMENT = {"dressing", "bibliotheque"}

MAJ_DEPOSE = "MAJ-CHNT-DEPOSE-07"
MAJ_ACCES = "MAJ-CHNT-ACCES-08"
MAJ_CENTRE = "MAJ-CHNT-CENTRE-09"

TOLERANCE_DIMENSIONS = 0.10  # au-delà de 10 % d'écart avec la dimension standard : prix à confirmer


# --------------------------------------------------------------------------- seuils

def lire_seuil(regle: Regle) -> tuple[str, float] | None:
    """'<= 1.30 W/m²K' -> ('<=', 1.30) ; 'Delta R > 0.22 m²K/W' -> ('>', 0.22)."""
    m = re.search(r"(<=|>=|<|>|≤|≥)\s*(\d+(?:[.,]\d+)?)", regle.seuil or "")
    if not m:
        return None
    op = {"≤": "<=", "≥": ">="}.get(m.group(1), m.group(1))
    return op, float(m.group(2).replace(",", "."))


def respecte(valeur: float, op: str, seuil: float) -> bool:
    return {"<=": valeur <= seuil, "<": valeur < seuil, ">=": valeur >= seuil, ">": valeur > seuil}[op]


# --------------------------------------------------------------------------- TVA

@dataclass
class DecisionTVA:
    taux: float | None
    code_regle: str | None
    justification: str
    certitude: str  # 'certaine', 'hypothese' (une info manque, Bruno doit confirmer)
    mention_devis: str = ""
    attestation_requise: bool = False

    def en_dict(self) -> dict:
        return self.__dict__.copy()


def logement_plus_de_2_ans(annee_construction: int | None, plus_de_2_ans: bool | None,
                           aujourd_hui: date | None = None) -> bool | None:
    if plus_de_2_ans is not None:
        return plus_de_2_ans
    if annee_construction:
        return (aujourd_hui or date.today()).year - annee_construction > 2
    return None


def determiner_tva(ref: Referentiel, *, type_ouvrage: str, produit: Produit | None,
                   usage: str = "logement", annee_construction: int | None = None,
                   plus_de_2_ans: bool | None = None, aujourd_hui: date | None = None) -> DecisionTVA:
    """Taux de TVA d'un ouvrage. usage : 'logement', 'local_professionnel' ou 'inconnu'."""

    def decision(code: str, justif: str, certitude: str) -> DecisionTVA:
        r = ref.regle(code)
        taux = r.taux_tva if r else None
        return DecisionTVA(taux, code, justif, certitude, r.mention_devis if r else "",
                           attestation_requise=bool(taux is not None and taux < 20))

    # 1. Agencement mobilier ou local professionnel : taux normal
    if type_ouvrage in TYPES_AGENCEMENT:
        return decision(REGLE_TAUX_NORMAL, "Agencement mobilier sur mesure : TVA au taux normal.", "certaine")
    if usage == "local_professionnel":
        return decision(REGLE_TAUX_NORMAL, "Ouvrage posé dans un local professionnel : TVA au taux normal.",
                        "certaine")

    # 2. Âge du logement
    age_ok = logement_plus_de_2_ans(annee_construction, plus_de_2_ans, aujourd_hui)
    if age_ok is False:
        return decision(REGLE_TAUX_NORMAL, "Logement de moins de 2 ans : travaux neufs, TVA 20 %.", "certaine")
    hypotheses = []
    if age_ok is None:
        hypotheses.append("âge du logement non précisé (supposé > 2 ans)")
    if usage == "inconnu":
        hypotheses.append("usage du local non précisé (supposé logement)")

    # 3. Éligibilité RGE selon la performance thermique du produit
    code_rge = REGLE_RGE_PAR_TYPE.get(type_ouvrage)
    regle_rge = ref.regle(code_rge) if code_rge else None
    seuil = lire_seuil(regle_rge) if regle_rge else None
    valeur = produit.coef_thermique if produit else None

    if regle_rge and seuil and valeur is not None:
        op, s = seuil
        grandeur = "Delta R" if code_rge == "RGE-VOLET-04" else ("Ud" if code_rge == "RGE-PORTE-03" else "Uw")
        if respecte(valeur, op, s):
            justif = f"{grandeur} {valeur:g} {op} {s:g} et logement de plus de 2 ans : {code_rge}."
            if hypotheses:
                justif += " Hypothèses : " + " ; ".join(hypotheses) + "."
            return decision(code_rge, justif, "hypothese" if hypotheses else "certaine")
        justif = (f"{grandeur} {valeur:g} ne respecte pas {op} {s:g} ({code_rge}) : "
                  "rénovation non RGE, TVA intermédiaire.")
    elif regle_rge:
        justif = (f"Performance thermique inconnue (produit hors catalogue) : {code_rge} non vérifiable, "
                  "TVA intermédiaire par prudence.")
        hypotheses.append("performance thermique à vérifier")
    else:
        justif = "Ouvrage sans règle RGE dédiée : rénovation, TVA intermédiaire."

    if hypotheses:
        justif += " Hypothèses : " + " ; ".join(hypotheses) + "."
    return decision(REGLE_RENO, justif, "hypothese" if hypotheses else "certaine")


# --------------------------------------------------------------------------- produit

@dataclass
class ChoixProduit:
    produit: Produit | None
    score: int
    raisons: list[str] = field(default_factory=list)
    alternatives: list[str] = field(default_factory=list)


def choisir_produit(ref: Referentiel, *, type_ouvrage: str, materiau: str | None = None,
                    vantaux: int | None = None, motorisation: str | None = None,
                    aujourd_hui: date | None = None) -> ChoixProduit:
    """Choisit la référence catalogue la plus proche. Le type d'ouvrage doit correspondre,
    le matériau aussi s'il est connu ; le reste départage. Aucun produit -> hors catalogue."""
    candidats = []
    for p in ref.produits:
        if p.type_ouvrage != type_ouvrage:
            continue
        if materiau and p.materiau and p.materiau != materiau:
            continue
        score, raisons = 50, [f"type {type_ouvrage}"]
        if materiau and p.materiau == materiau:
            score += 20
            raisons.append(f"matériau {materiau}")
        if vantaux is not None and p.vantaux is not None:
            if p.vantaux == vantaux:
                score += 15
                raisons.append(f"{vantaux} vantail(x)")
            else:
                score -= 15
                raisons.append(f"ATTENTION : {vantaux} vantail(x) demandé(s), catalogue en {p.vantaux}")
        if motorisation and p.motorisation:
            if p.motorisation == motorisation:
                score += 10
                raisons.append(f"motorisation {motorisation}")
            else:
                score -= 10
        accord = ref.accord(p.fournisseur)
        if accord and accord.statut(aujourd_hui) in ("actif", "expire_bientot"):
            score += 3  # à égalité, on préfère un fournisseur sous accord
        elif "atelier michel" in p.fournisseur.lower():
            score += 2  # ou la fabrication maison
        candidats.append((score, p, raisons))

    if not candidats:
        desc = " ".join(x for x in (type_ouvrage, materiau or "") if x)
        return ChoixProduit(None, 0, [f"aucune référence '{desc}' dans le catalogue"])
    candidats.sort(key=lambda c: -c[0])
    score, p, raisons = candidats[0]
    return ChoixProduit(p, score, raisons, [c[1].ref for c in candidats[1:]])


def ecart_dimensions(produit: Produit, largeur_cm: float | None, hauteur_cm: float | None) -> str | None:
    """Message si les dimensions relevées s'écartent de plus de 10 % du standard catalogue."""
    std = [d for d in (produit.largeur_cm, produit.hauteur_cm) if d]
    rel = [d for d in (largeur_cm, hauteur_cm) if d]
    if not std or not rel:
        return None
    if len(rel) == 2 and len(std) == 2:
        paires = list(zip(sorted(rel), sorted(std)))
    else:  # une seule cote relevée (ex. 'baie 240') : on la compare à la largeur standard
        paires = [(rel[0], produit.largeur_cm or std[0])]
    for r, s in paires:
        if abs(r - s) / s > TOLERANCE_DIMENSIONS:
            return (f"cotes relevées {' x '.join(f'{x:g}' for x in rel)} cm vs standard "
                    f"{produit.dimensions_standard} : prix catalogue à ajuster par Bruno")
    return None


# --------------------------------------------------------------------------- majorations

@dataclass
class Majoration:
    code: str
    pct: float
    motif: str
    certitude: str


def majorations_chantier(ref: Referentiel, *, etage: int | None,
                         ascenseur: bool | None, acces_difficile: bool | None,
                         hyper_centre_ou_abf: bool | None) -> list[Majoration]:
    """Majorations de temps de pose applicables à tout le chantier. Les pourcentages
    viennent du référentiel ; elles s'additionnent avec la dépose (25 % + 15 % = 40 %)."""
    res = []

    def ajouter(code, motif, certitude="certaine"):
        r = ref.regle(code)
        if r:
            res.append(Majoration(code, r.majoration_temps_pct, motif, certitude))

    if etage is not None and etage >= 2 and ascenseur is False:
        ajouter(MAJ_ACCES, f"{etage}e étage sans ascenseur")
    elif acces_difficile:
        ajouter(MAJ_ACCES, "accès difficile, manutention manuelle", "hypothese")
    if hyper_centre_ou_abf:
        ajouter(MAJ_CENTRE, "hyper-centre / zone ABF")
    return res


def majoration_depose(ref: Referentiel) -> Majoration | None:
    """Dépose de l'ancien dormant : s'applique ouvrage par ouvrage. À confirmer par Bruno
    (la règle vise un dormant scellé, pas une pose en rénovation)."""
    r = ref.regle(MAJ_DEPOSE)
    return Majoration(MAJ_DEPOSE, r.majoration_temps_pct, "dépose de l'ancien dormant", "hypothese") if r else None


# --------------------------------------------------------------------------- chiffrage

def arrondi(x: float) -> float:
    return round(x + 1e-9, 2)


def chiffrer_ligne(produit: Produit, quantite: int, majorations: list[Majoration],
                   ref: Referentiel, aujourd_hui: date | None = None) -> dict:
    """Prix d'une ligne : (prix de vente catalogue + pose majorée) x quantité.
    La remise fournisseur baisse le coût d'achat de Bruno (sa marge), pas le prix client."""
    pct = sum(m.pct for m in majorations)
    heures = produit.temps_pose_h * (1 + pct / 100)
    pose_u = heures * produit.taux_horaire_pose_ht
    fourniture_u = produit.prix_vente_base_ht
    total = quantite * (fourniture_u + pose_u)

    accord = ref.accord(produit.fournisseur)
    statut = accord.statut(aujourd_hui) if accord else None
    remise = accord.remise_pct if accord and statut in ("actif", "expire_bientot") else 0.0
    achat_net_u = produit.prix_achat_ht * (1 - remise / 100)
    marge_u = fourniture_u - achat_net_u
    return {
        "prix_fourniture_unitaire_ht": arrondi(fourniture_u),
        "heures_pose_unitaires": round(heures, 2),
        "majoration_pose_pct": pct,
        "cout_pose_unitaire_ht": arrondi(pose_u),
        "total_ligne_ht": arrondi(total),
        "interne": {  # pour Bruno uniquement, jamais sur le devis client
            "prix_achat_catalogue_ht": produit.prix_achat_ht,
            "remise_fournisseur_pct": remise,
            "statut_accord": statut,
            "prix_achat_net_ht": arrondi(achat_net_u),
            "marge_fourniture_unitaire_ht": arrondi(marge_u),
        },
    }
