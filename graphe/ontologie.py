"""Ontologie du graphe de connaissances (le « vocabulaire » du graphe).

Noeuds (labels) et clé unique de chacun :
    Produit       ref       une ligne de l'onglet Grille_Tarifs_Fournisseurs
    Fournisseur   nom       un fournisseur du référentiel OU vu sur une facture scannée
    Regle         code      une ligne de l'onglet Regles_RGE_2026
    Accord        id        une ligne de l'onglet Accords_Fournisseurs
    Categorie     nom       la colonne Categorie du catalogue ("Fenêtres Alu"...)
    TypeOuvrage   code      type normalisé (fenetre, volet_roulant...) : le pivot vers les règles

Relations :
    (Produit)-[:FOURNI_PAR]->(Fournisseur)        imposé par agent/referentiel.py
    (Accord)-[:AVEC]->(Fournisseur)               imposé par agent/referentiel.py
    (Produit)-[:DANS_CATEGORIE]->(Categorie)
    (Produit)-[:EST_UN]->(TypeOuvrage)
    (Regle)-[:CONCERNE]->(TypeOuvrage)            règles RGE et règle d'agencement (TVA 20 %)
    (Fournisseur)-[:ALIAS_DE]->(Fournisseur)      seulement si l'équivalence est CONFIRMÉE
                                                 (voir fournisseurs_factures.json)

Les noms de propriétés de Produit, Regle et Accord sont ceux que lit
agent/referentiel.py (Neo4jReferentiel) : ne pas les renommer sans prévenir Samy.
"""

from __future__ import annotations

from agent.regles import REGLE_RGE_PAR_TYPE, REGLE_TAUX_NORMAL, TYPES_AGENCEMENT
from agent.referentiel import TYPES_OUVRAGE

LABELS = ("Produit", "Fournisseur", "Regle", "Accord", "Categorie", "TypeOuvrage")
RELATIONS = ("FOURNI_PAR", "AVEC", "DANS_CATEGORIE", "EST_UN", "CONCERNE", "ALIAS_DE")

# Une contrainte d'unicité par label : c'est ce qui rend le chargement idempotent
# (MERGE retrouve le noeud existant au lieu d'en créer un deuxième) et rapide (index).
CONTRAINTES = [
    "CREATE CONSTRAINT produit_ref IF NOT EXISTS FOR (n:Produit) REQUIRE n.ref IS UNIQUE",
    "CREATE CONSTRAINT fournisseur_nom IF NOT EXISTS FOR (n:Fournisseur) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT regle_code IF NOT EXISTS FOR (n:Regle) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT accord_id IF NOT EXISTS FOR (n:Accord) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT categorie_nom IF NOT EXISTS FOR (n:Categorie) REQUIRE n.nom IS UNIQUE",
    "CREATE CONSTRAINT type_ouvrage_code IF NOT EXISTS FOR (n:TypeOuvrage) REQUIRE n.code IS UNIQUE",
]

# Quelle règle concerne quel type d'ouvrage. On réutilise la table du module agent
# pour que le graphe et le pré-devis ne puissent pas se contredire.
TYPES_PAR_REGLE: dict[str, list[str]] = {}
for _type, _code in REGLE_RGE_PAR_TYPE.items():
    TYPES_PAR_REGLE.setdefault(_code, []).append(_type)
TYPES_PAR_REGLE[REGLE_TAUX_NORMAL] = sorted(TYPES_AGENCEMENT)

__all__ = ["LABELS", "RELATIONS", "CONTRAINTES", "TYPES_PAR_REGLE", "TYPES_OUVRAGE"]
