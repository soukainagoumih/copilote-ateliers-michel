"""Étape 3 : les questions qu'on pose au graphe. Fonctions appelées par l'API et l'agent.

Chaque fonction prend un objet `graphe` (graphe.connexion.Graphe) et renvoie des dicts
prêts pour du JSON. Chaque réponse contient une liste `sources` : les identifiants
(ref produit, code règle, id accord) qui la justifient. Pas de source, pas d'affirmation.
"""

from __future__ import annotations

from datetime import date

from agent.referentiel import normaliser

ORIGINE = "graphe Neo4j"
REGLE_TVA_PAR_DEFAUT = "TVA-RENO-STD-05"
GRANDEURS = {"uw": "Uw", "ud": "Ud", "delta_r": "Delta R"}

# Statut d'un accord à une date donnée. Même logique que agent.referentiel.Accord.statut.
STATUT_ACCORD = """
CASE
  WHEN a.date_fin IS NOT NULL AND a.date_fin < date($jour) THEN 'expire'
  WHEN NOT a.actif THEN 'inactif'
  WHEN a.date_fin IS NOT NULL AND a.date_fin <= date($jour) + duration({days: $preavis}) THEN 'expire_bientot'
  ELSE 'actif'
END
"""

# Règles applicables à un produit : on passe par son type d'ouvrage (Produit -> TypeOuvrage <- Regle)
# et on compare sa valeur thermique au seuil, directement dans Cypher.
CYPHER_REGLES_PRODUIT = """
MATCH (p:Produit {ref: $ref})
OPTIONAL MATCH (p)-[:EST_UN]->(:TypeOuvrage)<-[:CONCERNE]-(r:Regle)
WITH p, r, CASE
    WHEN r IS NULL OR r.type <> 'eligibilite_rge' OR p.coef_thermique IS NULL THEN NULL
    WHEN r.seuil_operateur = '<=' THEN p.coef_thermique <= r.seuil_valeur
    WHEN r.seuil_operateur = '<'  THEN p.coef_thermique <  r.seuil_valeur
    WHEN r.seuil_operateur = '>=' THEN p.coef_thermique >= r.seuil_valeur
    WHEN r.seuil_operateur = '>'  THEN p.coef_thermique >  r.seuil_valeur
  END AS respecte
RETURN p {.ref, .designation, .type_ouvrage, .coef_thermique, .fournisseur} AS produit,
       collect(CASE WHEN r IS NULL THEN NULL ELSE r {.code, .type, .categorie, .seuil, .grandeur,
               .seuil_operateur, .seuil_valeur, .taux_tva, .mention_devis, .source_reglementaire,
               respecte: respecte} END) AS regles
"""

CYPHER_REGLE = """
MATCH (r:Regle {code: $code})
RETURN r {.code, .type, .categorie, .condition, .seuil, .taux_tva, .majoration_temps_pct,
          .mention_devis, .source_reglementaire} AS regle
"""

CYPHER_MAJORATIONS = """
MATCH (r:Regle {type: 'majoration'})
RETURN r {.code, .categorie, .condition, .majoration_temps_pct, .mention_devis, .source_reglementaire} AS regle
ORDER BY r.code
"""

CYPHER_PRIX_PRODUIT = f"""
MATCH (p:Produit {{ref: $ref}})-[:FOURNI_PAR]->(f:Fournisseur)
OPTIONAL MATCH (a:Accord)-[:AVEC]->(f)
RETURN p {{.ref, .designation, .categorie, .dimensions_standard, .prix_achat_ht, .coefficient_marge,
          .prix_vente_base_ht, .temps_pose_h, .taux_horaire_pose_ht, .source_catalogue}} AS produit,
       f.nom AS fournisseur,
       CASE WHEN a IS NULL THEN NULL ELSE a {{.id, .actif, .remise_pct, .date_fin, statut: {STATUT_ACCORD}}} END AS accord
"""

CYPHER_ALERTES_ACCORDS = f"""
MATCH (a:Accord)-[:AVEC]->(f:Fournisseur)
WITH a, f, {STATUT_ACCORD} AS statut
WHERE statut <> 'actif'
OPTIONAL MATCH (p:Produit)-[:FOURNI_PAR]->(f)
RETURN a.id AS accord, f.nom AS fournisseur, statut, a.remise_pct AS remise_pct, a.date_fin AS date_fin,
       CASE WHEN a.date_fin IS NULL THEN NULL ELSE duration.inDays(date($jour), a.date_fin).days END AS jours_restants,
       collect(p.ref) AS produits
ORDER BY date_fin, fournisseur
"""

CYPHER_FOURNISSEURS = """
MATCH (f:Fournisseur)
OPTIONAL MATCH (f)-[:ALIAS_DE]->(cible:Fournisseur)
OPTIONAL MATCH (a:Accord)-[:AVEC]->(f)
RETURN f.nom AS nom, f.nom_normalise AS nom_normalise, f.dans_referentiel AS dans_referentiel,
       f.source AS source, cible.nom AS alias_de, a.id AS accord,
       COUNT { (:Produit)-[:FOURNI_PAR]->(f) } AS nb_produits
ORDER BY dans_referentiel DESC, nom
"""

CYPHER_PRODUITS_DU_TYPE = """
MATCH (p:Produit)-[:EST_UN]->(:TypeOuvrage {code: $type_ouvrage})
WHERE $materiau IS NULL OR p.materiau = $materiau
RETURN p {.ref, .designation, .materiau, .vantaux, .prix_vente_base_ht, .fournisseur} AS produit
ORDER BY p.ref
"""


# --------------------------------------------------------------------------- sources

def source_regle(r: dict) -> dict:
    return {"type": "regle", "id": r["code"], "libelle": r.get("categorie", ""),
            "reference": r.get("source_reglementaire", ""), "origine": ORIGINE}


def source_produit(p: dict) -> dict:
    return {"type": "produit", "id": p["ref"], "libelle": p.get("designation", ""),
            "reference": p.get("source_catalogue", ""), "origine": ORIGINE}


def source_accord(a: dict) -> dict:
    return {"type": "accord", "id": a["id"], "libelle": f"Remise {a['remise_pct']:g} %",
            "reference": f"fin {a.get('date_fin') or '?'}", "origine": ORIGINE}


def _params_date(aujourd_hui: date | None, preavis_jours: int) -> dict:
    return {"jour": (aujourd_hui or date.today()).isoformat(), "preavis": preavis_jours}


def _date_fr(iso: str | None) -> str:
    """'2026-12-31' -> '31/12/2026'."""
    return "/".join(reversed(iso.split("-"))) if iso else "?"


def _nombre_fr(x: float) -> str:
    return f"{x:g}".replace(".", ",")


# --------------------------------------------------------------------------- règles

def regles_produit(graphe, ref: str) -> dict | None:
    """Règles RGE/TVA qui concernent un produit, seuil respecté ou non, et la TVA qui en découle
    SI le logement a plus de 2 ans et sert d'habitation (le pré-devis vérifie ces deux points)."""
    lignes = graphe.lire(CYPHER_REGLES_PRODUIT, ref=ref)
    if not lignes:
        return None
    produit, regles = lignes[0]["produit"], lignes[0]["regles"]

    agencement = next((r for r in regles if r["type"] == "tva"), None)
    eligible = next((r for r in regles if r["type"] == "eligibilite_rge" and r["respecte"]), None)
    rge = next((r for r in regles if r["type"] == "eligibilite_rge"), None)

    if agencement:
        retenue, justif = agencement, "Agencement mobilier sur mesure : TVA au taux normal."
    elif eligible:
        g = GRANDEURS.get(eligible["grandeur"], "valeur")
        retenue = eligible
        justif = (f"{g} {_nombre_fr(produit['coef_thermique'])} {eligible['seuil_operateur']} "
                  f"{_nombre_fr(eligible['seuil_valeur'])} : seuil {eligible['code']} respecté.")
    else:
        retenue = graphe.lire(CYPHER_REGLE, code=REGLE_TVA_PAR_DEFAUT)[0]["regle"]
        if rge and rge["respecte"] is False:
            g = GRANDEURS.get(rge["grandeur"], "valeur")
            justif = (f"{g} {_nombre_fr(produit['coef_thermique'])} ne respecte pas "
                      f"{rge['seuil_operateur']} {_nombre_fr(rge['seuil_valeur'])} ({rge['code']}) : "
                      "rénovation non RGE, TVA intermédiaire.")
        elif rge:
            justif = f"Valeur thermique inconnue : {rge['code']} non vérifiable, TVA intermédiaire par prudence."
        else:
            justif = "Aucune règle RGE pour ce type d'ouvrage : rénovation, TVA intermédiaire."

    citees = regles + ([retenue] if retenue not in regles else [])
    return {
        "produit": produit,
        "regles": regles,
        "tva": {"taux": retenue["taux_tva"], "code_regle": retenue["code"], "justification": justif,
                "mention_devis": retenue.get("mention_devis", ""),
                "conditions": [] if agencement else ["logement achevé depuis plus de 2 ans",
                                                     "usage d'habitation"]},
        "sources": [{"type": "produit", "id": produit["ref"], "libelle": produit["designation"],
                     "reference": "", "origine": ORIGINE}] + [source_regle(r) for r in citees],
    }


def regle(graphe, code: str) -> dict | None:
    lignes = graphe.lire(CYPHER_REGLE, code=code)
    return lignes[0]["regle"] if lignes else None


def majorations(graphe) -> list[dict]:
    """Majorations de temps de pose (dépose totale, étage sans ascenseur, hyper-centre)."""
    return [l["regle"] for l in graphe.lire(CYPHER_MAJORATIONS)]


# --------------------------------------------------------------------------- prix et accords

def prix_produit(graphe, ref: str, aujourd_hui: date | None = None, preavis_jours: int = 30) -> dict | None:
    """Prix catalogue d'un produit, son fournisseur et l'accord en vigueur (remise sur l'achat).
    Le prix proposé reste à valider par Bruno."""
    lignes = graphe.lire(CYPHER_PRIX_PRODUIT, ref=ref, **_params_date(aujourd_hui, preavis_jours))
    if not lignes:
        return None
    l = lignes[0]
    p, a = l["produit"], l["accord"]
    remise = a["remise_pct"] if a and a["statut"] in ("actif", "expire_bientot") else 0.0
    sources = [source_produit(p)] + ([source_accord(a)] if a else [])
    return {
        "produit": p,
        "fournisseur": l["fournisseur"],
        "accord": a,
        "remise_appliquee_pct": remise,
        "prix_achat_remise_ht": round(p["prix_achat_ht"] * (1 - remise / 100), 2),
        "prix_vente_base_ht": p["prix_vente_base_ht"],
        "pose_ht": round(p["temps_pose_h"] * p["taux_horaire_pose_ht"], 2),
        "a_valider_par_bruno": True,
        "sources": sources,
    }


def alertes_accords(graphe, aujourd_hui: date | None = None, preavis_jours: int = 30) -> list[dict]:
    """Accords expirés, inactifs ou qui expirent dans `preavis_jours` jours, pour le brief du matin."""
    alertes = []
    for l in graphe.lire(CYPHER_ALERTES_ACCORDS, **_params_date(aujourd_hui, preavis_jours)):
        nb = len(l["produits"])
        concernes = f"{nb} produit{'s' if nb > 1 else ''} du catalogue concerné{'s' if nb > 1 else ''}"
        if l["statut"] == "expire_bientot":
            niveau = "attention"
            message = (f"L'accord {l['fournisseur']} (remise {_nombre_fr(l['remise_pct'])} %) expire le "
                       f"{_date_fr(l['date_fin'])}, dans {l['jours_restants']} jours : {concernes}. À renégocier.")
        else:
            niveau = "info" if l["statut"] == "inactif" else "attention"
            message = (f"Accord {l['fournisseur']} {'inactif' if l['statut'] == 'inactif' else 'expiré'}"
                       f"{' depuis le ' + _date_fr(l['date_fin']) if l['statut'] == 'expire' else ''} : "
                       f"prix d'achat sans remise ({concernes}).")
        alertes.append({**l, "niveau": niveau, "message": message,
                        "sources": [{"type": "accord", "id": l["accord"], "libelle": l["fournisseur"],
                                     "reference": f"fin {l['date_fin']}", "origine": ORIGINE}]})
    return alertes


# --------------------------------------------------------------------------- fournisseurs

def fournisseurs(graphe) -> list[dict]:
    return graphe.lire(CYPHER_FOURNISSEURS)


def resoudre_fournisseur(graphe, nom: str) -> dict:
    """Retrouve un fournisseur à partir d'un nom lu sur une facture ('KPRO Menuiseries'...).
    Ne fabrique jamais d'équivalence : un alias n'existe que s'il a été confirmé."""
    cible = normaliser(nom)
    tous = fournisseurs(graphe)
    trouve = (next((f for f in tous if f["nom_normalise"] == cible), None)
              or next((f for f in tous if cible and (cible in f["nom_normalise"] or f["nom_normalise"] in cible)),
                      None))
    if not trouve:
        return {"nom_demande": nom, "trouve": None, "dans_referentiel": False, "alias_de": None, "accord": None,
                "message": f"« {nom} » est inconnu du graphe (ni référentiel, ni factures connues)."}
    reference = trouve if trouve["dans_referentiel"] else next(
        (f for f in tous if f["nom"] == trouve["alias_de"]), None)
    if trouve["dans_referentiel"]:
        message = f"« {trouve['nom']} » est un fournisseur du référentiel."
    elif reference:
        message = f"« {trouve['nom']} » est un alias confirmé de « {reference['nom']} »."
    else:
        message = (f"« {trouve['nom']} » apparaît sur les factures mais pas dans le référentiel : "
                   "pas d'accord connu, équivalence avec un fournisseur du catalogue non confirmée.")
    return {"nom_demande": nom, "trouve": trouve["nom"], "dans_referentiel": trouve["dans_referentiel"],
            "alias_de": trouve["alias_de"], "accord": reference["accord"] if reference else None,
            "message": message}


def produits_du_type(graphe, type_ouvrage: str, materiau: str | None = None) -> list[dict]:
    """Produits du catalogue d'un type donné (ex. 'volet_battant' -> aucun : hors catalogue)."""
    return [l["produit"] for l in graphe.lire(CYPHER_PRODUITS_DU_TYPE, type_ouvrage=type_ouvrage,
                                               materiau=materiau)]
