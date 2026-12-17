"""Étape 2 : écrire le référentiel dans Neo4j. Idempotent : on peut le relancer autant
de fois qu'on veut, le graphe final est le même (MERGE sur des clés uniques + SET).

    python -m graphe.chargement                 # charge data/2-Referentiels-Ateliers-Michel.xlsx
    python -m graphe.chargement --excel autre.xlsx

Ce qui n'est plus dans l'Excel est supprimé du graphe (synchronisation), sauf avec --sans-purge.
"""

from __future__ import annotations

import argparse

from . import extraction
from .connexion import Graphe
from .ontologie import CONTRAINTES

# Chaque requête : UNWIND parcourt la liste envoyée en paramètre, MERGE crée le noeud
# s'il n'existe pas (sinon le retrouve), SET remplace ses propriétés.
# Les anciennes relations sortantes sont supprimées puis recréées : si un produit
# change de fournisseur dans l'Excel, il n'en garde pas deux.

CYPHER_FOURNISSEURS = """
UNWIND $lignes AS f
MERGE (n:Fournisseur {nom: f.nom})
SET n = f
"""

CYPHER_CATEGORIES = "UNWIND $lignes AS nom MERGE (:Categorie {nom: nom})"

CYPHER_TYPES = "UNWIND $lignes AS code MERGE (:TypeOuvrage {code: code})"

CYPHER_PRODUITS = """
UNWIND $lignes AS l
MERGE (p:Produit {ref: l.props.ref})
SET p = l.props
WITH p, l
OPTIONAL MATCH (p)-[ancienne:FOURNI_PAR|DANS_CATEGORIE|EST_UN]->()
DELETE ancienne
WITH DISTINCT p, l
MATCH (f:Fournisseur {nom: l.fournisseur})
MATCH (c:Categorie {nom: l.categorie})
MATCH (t:TypeOuvrage {code: l.type_ouvrage})
MERGE (p)-[:FOURNI_PAR]->(f)
MERGE (p)-[:DANS_CATEGORIE]->(c)
MERGE (p)-[:EST_UN]->(t)
"""

CYPHER_REGLES = """
UNWIND $lignes AS l
MERGE (r:Regle {code: l.props.code})
SET r = l.props
WITH r, l
OPTIONAL MATCH (r)-[ancienne:CONCERNE]->()
DELETE ancienne
WITH DISTINCT r, l
UNWIND l.types AS code_type
MATCH (t:TypeOuvrage {code: code_type})
MERGE (r)-[:CONCERNE]->(t)
"""

CYPHER_ACCORDS = """
UNWIND $lignes AS l
MERGE (a:Accord {id: l.props.id})
SET a = l.props, a.date_fin = CASE WHEN l.date_fin IS NULL THEN NULL ELSE date(l.date_fin) END
WITH a, l
OPTIONAL MATCH (a)-[ancienne:AVEC]->()
DELETE ancienne
WITH DISTINCT a, l
MATCH (f:Fournisseur {nom: l.fournisseur})
MERGE (a)-[:AVEC]->(f)
"""

CYPHER_ALIAS = """
MATCH ()-[ancien:ALIAS_DE]->() DELETE ancien
WITH count(*) AS _
UNWIND $lignes AS l
MATCH (f:Fournisseur {nom: l.nom}), (cible:Fournisseur {nom: l.alias_de})
MERGE (f)-[:ALIAS_DE]->(cible)
"""

# Purge : un noeud dont la clé n'est plus dans les données est supprimé avec ses relations.
CYPHER_PURGE = {
    "Produit": "MATCH (n:Produit) WHERE NOT n.ref IN $cles DETACH DELETE n",
    "Fournisseur": "MATCH (n:Fournisseur) WHERE NOT n.nom IN $cles DETACH DELETE n",
    "Regle": "MATCH (n:Regle) WHERE NOT n.code IN $cles DETACH DELETE n",
    "Accord": "MATCH (n:Accord) WHERE NOT n.id IN $cles DETACH DELETE n",
    "Categorie": "MATCH (n:Categorie) WHERE NOT n.nom IN $cles DETACH DELETE n",
    "TypeOuvrage": "MATCH (n:TypeOuvrage) WHERE NOT n.code IN $cles DETACH DELETE n",
}

CYPHER_RESUME = """
RETURN COUNT { (:Produit) } AS produits, COUNT { (:Fournisseur) } AS fournisseurs,
       COUNT { (:Regle) } AS regles, COUNT { (:Accord) } AS accords,
       COUNT { (:Categorie) } AS categories, COUNT { (:TypeOuvrage) } AS types_ouvrage,
       COUNT { ()-[]->() } AS relations
"""


def cles(donnees: dict) -> dict[str, list]:
    return {
        "Produit": [p["props"]["ref"] for p in donnees["produits"]],
        "Fournisseur": [f["nom"] for f in donnees["fournisseurs"]],
        "Regle": [r["props"]["code"] for r in donnees["regles"]],
        "Accord": [a["props"]["id"] for a in donnees["accords"]],
        "Categorie": donnees["categories"],
        "TypeOuvrage": donnees["types"],
    }


def charger(graphe: Graphe, donnees: dict, purger: bool = True) -> dict:
    """Écrit `donnees` (sortie de extraction.construire) dans le graphe et renvoie le résumé."""
    for c in CONTRAINTES:
        graphe.ecrire(c)
    # L'ordre compte : les noeuds cibles (fournisseurs, catégories, types) avant les relations.
    graphe.ecrire(CYPHER_FOURNISSEURS, lignes=donnees["fournisseurs"])
    graphe.ecrire(CYPHER_CATEGORIES, lignes=donnees["categories"])
    graphe.ecrire(CYPHER_TYPES, lignes=donnees["types"])
    graphe.ecrire(CYPHER_PRODUITS, lignes=donnees["produits"])
    graphe.ecrire(CYPHER_REGLES, lignes=donnees["regles"])
    graphe.ecrire(CYPHER_ACCORDS, lignes=donnees["accords"])
    graphe.ecrire(CYPHER_ALIAS, lignes=donnees["alias"])
    if purger:
        for label, valeurs in cles(donnees).items():
            graphe.ecrire(CYPHER_PURGE[label], cles=valeurs)
    return resume(graphe)


def resume(graphe: Graphe) -> dict:
    return graphe.lire(CYPHER_RESUME)[0]


def main(argv: list[str] | None = None) -> None:
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description="Charge le référentiel Excel dans Neo4j.")
    parser.add_argument("--excel", help="chemin du référentiel (défaut : data/2-Referentiels-Ateliers-Michel.xlsx)")
    parser.add_argument("--sans-purge", action="store_true", help="ne supprime pas ce qui a disparu de l'Excel")
    args = parser.parse_args(argv)

    donnees = extraction.depuis_excel(args.excel)
    with Graphe.depuis_env() as graphe:
        bilan = charger(graphe, donnees, purger=not args.sans_purge)
    print("Graphe chargé :", ", ".join(f"{v} {k}" for k, v in bilan.items()))


if __name__ == "__main__":
    main()
