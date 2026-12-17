"""Accès au référentiel de Bruno (produits, règles RGE/TVA, accords fournisseurs).

Deux sources possibles, même interface :
- ExcelReferentiel : lit data/2-Referentiels-Ateliers-Michel.xlsx (marche tout de suite) ;
- Neo4jReferentiel : lit le graphe de Hocine (activé si NEO4J_URI est défini et
  REFERENTIEL_SOURCE=neo4j). Les requêtes Cypher sont regroupées en haut de la classe
  pour être alignées facilement sur l'ontologie réelle du graphe.

Le reste du module agent ne dépend que des dataclasses ci-dessous.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CHEMIN_EXCEL_DEFAUT = RACINE / "data" / "2-Referentiels-Ateliers-Michel.xlsx"


# --------------------------------------------------------------------------- utilitaires

def normaliser(texte: str | None) -> str:
    """Minuscules, sans accents, espaces simples. Sert aux comparaisons de texte."""
    if not texte:
        return ""
    t = unicodedata.normalize("NFKD", str(texte))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower().replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def nombre(valeur) -> float | None:
    """'1 470,00 €' -> 1470.0 ; '2,5 h' -> 2.5 ; '5,5%' -> 5.5 ; None/'' -> None."""
    if valeur is None:
        return None
    if isinstance(valeur, (int, float)):
        return float(valeur)
    t = str(valeur).replace("\u202f", "").replace("\xa0", "").replace(" ", "")
    m = re.search(r"-?\d+(?:[.,]\d+)?", t)
    return float(m.group(0).replace(",", ".")) if m else None


def date_iso(valeur) -> date | None:
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    t = str(valeur).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    return None


# --------------------------------------------------------------------------- modèle

TYPES_OUVRAGE = (
    "fenetre", "porte_fenetre", "baie_coulissante", "baie_galandage", "porte_entree",
    "volet_roulant", "volet_battant", "dressing", "bibliotheque", "autre",
)


def analyser_designation(texte: str) -> dict:
    """Déduit type d'ouvrage, matériau, nombre de vantaux et motorisation d'un libellé libre.

    Utilisé pour le catalogue ET pour les lignes de factures fournisseurs
    ("FEN PVC 2V", "Porte-fenêtre PVC", "Volet roulant électrique"...).
    """
    t = normaliser(texte).replace("-", " ")
    t_compact = t.replace(" ", "")
    if "volet roulant" in t or re.search(r"\bvr\b", t) or t_compact.startswith("vr"):
        type_ouvrage = "volet_roulant"
    elif "volet battant" in t or re.search(r"\bvb\b", t) or t_compact.startswith("vb"):
        type_ouvrage = "volet_battant"
    elif "galandage" in t:
        type_ouvrage = "baie_galandage"
    elif "baie" in t or "coulissant" in t:
        type_ouvrage = "baie_coulissante"
    elif "porte fenetre" in t or re.search(r"\bpf\b", t) or t_compact.startswith("pf"):
        type_ouvrage = "porte_fenetre"
    elif "porte d'entree" in t or "porte entree" in t or re.search(r"\bpe\b", t):
        type_ouvrage = "porte_entree"
    elif "dressing" in t:
        type_ouvrage = "dressing"
    elif "biblioth" in t:
        type_ouvrage = "bibliotheque"
    elif "fenetre" in t or t_compact.startswith("fen"):
        type_ouvrage = "fenetre"
    else:
        type_ouvrage = "autre"

    if "alu" in t:
        materiau = "alu"
    elif "pvc" in t:
        materiau = "pvc"
    elif any(m in t for m in ("bois", "chene", "meleze")):
        materiau = "bois"
    else:
        materiau = None

    vantaux = None
    m = re.search(r"(\d)\s*(?:vantaux|vantail|v\b)", t)
    if m:
        vantaux = int(m.group(1))
    elif "oscillo" in t:
        vantaux = 1

    if "solaire" in t:
        motorisation = "solaire"
    elif any(m in t for m in ("motoris", "elec", "radio", "somfy")):
        motorisation = "electrique"
    else:
        motorisation = None

    return {"type_ouvrage": type_ouvrage, "materiau": materiau,
            "vantaux": vantaux, "motorisation": motorisation}


@dataclass
class Produit:
    ref: str
    categorie: str
    fournisseur: str
    designation: str
    dimensions_standard: str
    prix_achat_ht: float
    coefficient_marge: float
    prix_vente_base_ht: float
    temps_pose_h: float
    taux_horaire_pose_ht: float
    coef_thermique: float | None  # Uw (menuiseries) ou Delta R (volets), selon le type
    source_catalogue: str
    # attributs déduits
    type_ouvrage: str = "autre"
    materiau: str | None = None
    vantaux: int | None = None
    motorisation: str | None = None
    largeur_cm: float | None = None
    hauteur_cm: float | None = None

    def __post_init__(self):
        info = analyser_designation(f"{self.categorie} {self.designation}")
        self.type_ouvrage = info["type_ouvrage"]
        self.materiau = info["materiau"]
        self.vantaux = info["vantaux"]
        self.motorisation = info["motorisation"]
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*x\s*(\d+(?:[.,]\d+)?)", self.dimensions_standard or "")
        if m:
            # Convention des fiches : hauteur x largeur (ex. baie '215 x 210', porte '215 x 90').
            self.hauteur_cm = nombre(m.group(1))
            self.largeur_cm = nombre(m.group(2))

    def en_dict(self) -> dict:
        return asdict(self)


@dataclass
class Regle:
    code: str
    categorie: str
    condition: str
    seuil: str
    taux_tva: float | None
    majoration_temps_pct: float
    mention_devis: str
    source_reglementaire: str

    def en_dict(self) -> dict:
        return asdict(self)


@dataclass
class Accord:
    fournisseur: str
    actif: bool
    remise_pct: float
    date_fin: date | None
    note: str = ""

    def statut(self, aujourd_hui: date | None = None, preavis_jours: int = 30) -> str:
        """'actif', 'expire_bientot', 'expire' ou 'inactif'."""
        jour = aujourd_hui or date.today()
        if self.date_fin and self.date_fin < jour:
            return "expire"
        if not self.actif:
            return "inactif"
        if self.date_fin and (self.date_fin - jour).days <= preavis_jours:
            return "expire_bientot"
        return "actif"

    def en_dict(self, aujourd_hui: date | None = None) -> dict:
        d = asdict(self)
        d["date_fin"] = self.date_fin.isoformat() if self.date_fin else None
        d["statut"] = self.statut(aujourd_hui)
        return d


@dataclass
class Referentiel:
    produits: list[Produit]
    regles: list[Regle]
    accords: list[Accord]
    origine: str = "excel"  # 'excel' ou 'neo4j' : affiché dans les sources
    fichier: str = ""

    # -- accès
    def produit(self, ref: str) -> Produit | None:
        cible = normaliser(ref)
        return next((p for p in self.produits if normaliser(p.ref) == cible), None)

    def regle(self, code: str) -> Regle | None:
        cible = normaliser(code)
        return next((r for r in self.regles if normaliser(r.code) == cible), None)

    def accord(self, fournisseur: str) -> Accord | None:
        cible = normaliser(fournisseur)
        exact = next((a for a in self.accords if normaliser(a.fournisseur) == cible), None)
        if exact:
            return exact
        return next((a for a in self.accords
                     if cible and (cible in normaliser(a.fournisseur)
                                   or normaliser(a.fournisseur) in cible)), None)

    # -- citations : chaque réponse renvoie ces objets, jamais un texte inventé
    def source_produit(self, p: Produit) -> dict:
        return {"type": "produit", "id": p.ref, "libelle": p.designation,
                "reference": p.source_catalogue, "origine": self._origine("Grille_Tarifs_Fournisseurs")}

    def source_regle(self, r: Regle) -> dict:
        return {"type": "regle", "id": r.code, "libelle": r.categorie,
                "reference": r.source_reglementaire, "origine": self._origine("Regles_RGE_2026")}

    def source_accord(self, a: Accord) -> dict:
        return {"type": "accord", "id": a.fournisseur, "libelle": f"Remise {a.remise_pct:g} %",
                "reference": f"fin {a.date_fin.isoformat() if a.date_fin else '?'}",
                "origine": self._origine("Accords_Fournisseurs")}

    def _origine(self, onglet: str) -> str:
        if self.origine == "neo4j":
            return "graphe Neo4j"
        return f"référentiel Excel · onglet {onglet}"


# --------------------------------------------------------------------------- chargement Excel

def charger_excel(chemin: str | Path | None = None) -> Referentiel:
    import openpyxl

    chemin = Path(chemin or os.getenv("REFERENTIEL_PATH") or CHEMIN_EXCEL_DEFAUT)
    if not chemin.exists():
        raise FileNotFoundError(
            f"Référentiel introuvable : {chemin}. Copiez 2-Referentiels-Ateliers-Michel.xlsx "
            "dans data/ ou définissez REFERENTIEL_PATH.")
    wb = openpyxl.load_workbook(chemin, data_only=True, read_only=True)

    def lignes(onglet: str) -> list[dict]:
        ws = wb[onglet]
        rows = list(ws.iter_rows(values_only=True))
        entetes = [str(h).strip() if h else "" for h in rows[0]]
        return [dict(zip(entetes, r)) for r in rows[1:] if any(c not in (None, "") for c in r)]

    produits = [
        Produit(
            ref=str(l["Ref_Produit"]).strip(),
            categorie=str(l["Categorie"] or ""),
            fournisseur=str(l["Fournisseur"] or ""),
            designation=str(l["Designation"] or ""),
            dimensions_standard=str(l["Dimensions_Standard"] or ""),
            prix_achat_ht=nombre(l["Prix_Achat_HT"]) or 0.0,
            coefficient_marge=nombre(l["Coefficient_Marge"]) or 1.0,
            prix_vente_base_ht=nombre(l["Prix_Vente_Base_HT"]) or 0.0,
            temps_pose_h=nombre(l["Temps_Pose_Heures"]) or 0.0,
            taux_horaire_pose_ht=nombre(l["Taux_Horaire_Pose_HT"]) or 0.0,
            coef_thermique=nombre(l["Coef_Uw_Thermique"]),
            source_catalogue=str(l["Source_Catalogue"] or ""),
        )
        for l in lignes("Grille_Tarifs_Fournisseurs")
    ]
    regles = [
        Regle(
            code=str(l["Code_Regle"]).strip(),
            categorie=str(l["Categorie_Regle"] or ""),
            condition=str(l["Condition_Declenchement"] or ""),
            seuil=str(l["Seuil_Technique_Uw"] or ""),
            taux_tva=nombre(l["Taux_TVA_Applicable"]),
            majoration_temps_pct=nombre(l["Majoration_Temps_Pose_Pct"]) or 0.0,
            mention_devis=str(l["Mention_Obligatoire_Devis"] or ""),
            source_reglementaire=str(l["Source_Reglementaire"] or ""),
        )
        for l in lignes("Regles_RGE_2026")
    ]
    accords = [
        Accord(
            fournisseur=str(l["Fournisseur"]).strip(),
            actif=normaliser(l["Accord_Actif"]) in ("oui", "true", "1", "yes"),
            remise_pct=nombre(l["Remise_Negociee_Pct"]) or 0.0,
            date_fin=date_iso(l["Date_Fin_Accord"]),
            note=str(l.get("Note") or ""),
        )
        for l in lignes("Accords_Fournisseurs")
    ]
    return Referentiel(produits, regles, accords, origine="excel", fichier=str(chemin))


# --------------------------------------------------------------------------- chargement Neo4j

class Neo4jReferentiel:
    """Charge le référentiel depuis le graphe. À ALIGNER avec l'ontologie de Hocine :
    seules les trois requêtes ci-dessous sont à adapter (noms de labels et de propriétés)."""

    CYPHER_PRODUITS = """
        MATCH (p:Produit)
        OPTIONAL MATCH (p)-[:FOURNI_PAR]->(f:Fournisseur)
        RETURN p.ref AS ref, p.categorie AS categorie, coalesce(f.nom, p.fournisseur) AS fournisseur,
               p.designation AS designation, p.dimensions_standard AS dimensions_standard,
               p.prix_achat_ht AS prix_achat_ht, p.coefficient_marge AS coefficient_marge,
               p.prix_vente_base_ht AS prix_vente_base_ht, p.temps_pose_h AS temps_pose_h,
               p.taux_horaire_pose_ht AS taux_horaire_pose_ht, p.coef_thermique AS coef_thermique,
               p.source_catalogue AS source_catalogue
    """
    CYPHER_REGLES = """
        MATCH (r:Regle)
        RETURN r.code AS code, r.categorie AS categorie, r.condition AS condition, r.seuil AS seuil,
               r.taux_tva AS taux_tva, r.majoration_temps_pct AS majoration_temps_pct,
               r.mention_devis AS mention_devis, r.source_reglementaire AS source_reglementaire
    """
    CYPHER_ACCORDS = """
        MATCH (a:Accord)-[:AVEC]->(f:Fournisseur)
        RETURN f.nom AS fournisseur, a.actif AS actif, a.remise_pct AS remise_pct,
               a.date_fin AS date_fin, a.note AS note
    """

    @classmethod
    def charger(cls) -> Referentiel:
        from neo4j import GraphDatabase

        driver = GraphDatabase.driver(os.environ["NEO4J_URI"],
                                      auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        with driver, driver.session() as s:
            prods = [Produit(**{k: (nombre(v) if k in _CHAMPS_NUM else (v or "")) for k, v in r.data().items()})
                     for r in s.run(cls.CYPHER_PRODUITS)]
            regles = [Regle(code=r["code"], categorie=r["categorie"] or "", condition=r["condition"] or "",
                            seuil=r["seuil"] or "", taux_tva=nombre(r["taux_tva"]),
                            majoration_temps_pct=nombre(r["majoration_temps_pct"]) or 0.0,
                            mention_devis=r["mention_devis"] or "",
                            source_reglementaire=r["source_reglementaire"] or "")
                      for r in s.run(cls.CYPHER_REGLES)]
            accords = [Accord(fournisseur=r["fournisseur"], actif=bool(r["actif"]) if not isinstance(r["actif"], str)
                              else normaliser(r["actif"]) == "oui",
                              remise_pct=nombre(r["remise_pct"]) or 0.0,
                              date_fin=date_iso(str(r["date_fin"]) if r["date_fin"] else None),
                              note=r["note"] or "")
                       for r in s.run(cls.CYPHER_ACCORDS)]
        return Referentiel(prods, regles, accords, origine="neo4j")


_CHAMPS_NUM = {"prix_achat_ht", "coefficient_marge", "prix_vente_base_ht", "temps_pose_h",
               "taux_horaire_pose_ht", "coef_thermique"}


@lru_cache(maxsize=1)
def get_referentiel() -> Referentiel:
    """Référentiel partagé par l'API. REFERENTIEL_SOURCE=neo4j pour lire le graphe."""
    if os.getenv("REFERENTIEL_SOURCE", "excel").lower() == "neo4j":
        return Neo4jReferentiel.charger()
    return charger_excel()
