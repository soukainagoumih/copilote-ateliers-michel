"""Création de la base SQL et chargement des données nettoyées.

Attention : relancer ce script efface les tables et les recharge depuis les fichiers.
"""

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine

from backend.nettoyage import nettoyer_accords, nettoyer_compta, nettoyer_devis, nettoyer_planning

RACINE = Path(__file__).parent.parent
SCHEMA = Path(__file__).parent / "schema.sql"


@lru_cache
def connexion():
    """Utilise DATABASE_URL (Neon) si elle existe, sinon un fichier SQLite local."""
    load_dotenv(RACINE / ".env")
    url = os.getenv("DATABASE_URL") or f"sqlite:///{(RACINE / 'ateliers.db').as_posix()}"
    # Neon donne une adresse postgresql://, SQLAlchemy a besoin du nom du pilote.
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url, pool_pre_ping=True)


def charger(moteur):
    devis = nettoyer_devis()
    poses = nettoyer_planning()
    compta = nettoyer_compta()

    noms = sorted(set(devis["client"]) | set(poses["client"]))
    clients = pd.DataFrame({"id": range(1, len(noms) + 1), "nom": noms})
    id_client = dict(zip(clients["nom"], clients["id"]))

    for table in (devis, poses):
        table.insert(0, "client_id", table.pop("client").map(id_client))
    for table in (poses, compta):
        table.insert(0, "id", range(1, len(table) + 1))

    # Une seule transaction : en cas d'erreur, l'ancienne base reste intacte.
    with moteur.begin() as c:
        for commande in SCHEMA.read_text(encoding="utf-8").split(";"):
            if commande.strip():
                c.exec_driver_sql(commande)
        lignes = {
            "client": clients,
            "devis": devis,
            "pose": poses,
            "ecriture_compta": compta,
            "accord_fournisseur": nettoyer_accords(),
        }
        for nom, table in lignes.items():
            table.to_sql(nom, c, if_exists="append", index=False)
    return {nom: len(table) for nom, table in lignes.items()}


if __name__ == "__main__":
    moteur = connexion()
    print(f"Base : {moteur.dialect.name}")
    for nom, nombre in charger(moteur).items():
        print(f"{nom} : {nombre} lignes")
