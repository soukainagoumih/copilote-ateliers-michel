"""Connexion à Neo4j (Aura en production, Docker en local).

Les identifiants viennent UNIQUEMENT des variables d'environnement (fichier .env,
jamais commité) : NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_DATABASE (optionnel).
"""

from __future__ import annotations

import os
from datetime import date, datetime

from neo4j import GraphDatabase, RoutingControl


class GrapheIndisponible(RuntimeError):
    """NEO4J_URI absent ou base injoignable."""


def _en_python(valeur):
    """Les dates Neo4j deviennent des chaînes ISO, pour l'API (JSON) et les tests."""
    if hasattr(valeur, "to_native"):
        valeur = valeur.to_native()
    if isinstance(valeur, (date, datetime)):
        return valeur.isoformat()
    if isinstance(valeur, list):
        return [_en_python(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _en_python(v) for k, v in valeur.items()}
    return valeur


class Graphe:
    """Petite enveloppe autour du driver : lire() et ecrire() renvoient des listes de dicts."""

    def __init__(self, uri: str, utilisateur: str, mot_de_passe: str, base: str | None = None):
        # Le type ALIAS_DE peut ne pas exister tant qu'aucun alias n'est confirmé :
        # on coupe cet avertissement (« type inconnu ») qui n'est pas une erreur ici.
        self.driver = GraphDatabase.driver(uri, auth=(utilisateur, mot_de_passe),
                                           notifications_disabled_classifications=["UNRECOGNIZED"])
        self.base = base

    @classmethod
    def depuis_env(cls) -> "Graphe":
        uri = os.getenv("NEO4J_URI")
        if not uri or not os.getenv("NEO4J_PASSWORD"):
            raise GrapheIndisponible("NEO4J_URI et NEO4J_PASSWORD doivent être définis (voir .env.example).")
        return cls(uri, os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"],
                   os.getenv("NEO4J_DATABASE") or None)

    def _executer(self, cypher: str, params: dict, routage) -> list[dict]:
        resultat = self.driver.execute_query(cypher, params, database_=self.base, routing_=routage)
        return [_en_python(r.data()) for r in resultat.records]

    def lire(self, cypher: str, **params) -> list[dict]:
        return self._executer(cypher, params, RoutingControl.READ)

    def ecrire(self, cypher: str, **params) -> list[dict]:
        return self._executer(cypher, params, RoutingControl.WRITE)

    def fermer(self):
        self.driver.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()
