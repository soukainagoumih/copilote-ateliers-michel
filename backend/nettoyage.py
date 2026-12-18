"""Nettoyage des fichiers de Bruno : devis, planning des poses, comptabilité, accords fournisseurs."""

import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

DOSSIER_DATA = Path(__file__).parent.parent / "data"
DATA = DOSSIER_DATA / "3-Donnees-Ateliers-Michel-FICTIF"
FICHIER_DEVIS = DATA / "01-Tableurs-de-Bruno" / "SUIVI DEVIS 2026 v3 FINAL (2).xlsx"
FICHIER_PLANNING = DATA / "01-Tableurs-de-Bruno" / "planning poses 2026.xlsx"
FICHIER_COMPTA = DATA / "02-Comptabilite" / "export_compta_2026_cabinet.csv"
FICHIER_REFERENTIEL = DOSSIER_DATA / "2-Referentiels-Ateliers-Michel.xlsx"

ANNEE = 2026

# Hypothèse à valider avec le groupe : « ok » veut dire « signé ».
STATUTS = {
    "signé": "signé",
    "signe": "signé",
    "ok": "signé",
    "envoyé": "envoyé",
    "relancé 2x": "relancé",
    "en attente": "en attente",
    "à refaire": "à refaire",
    "perdu": "perdu",
}

JOURS = {"lun": "lundi", "mar": "mardi", "mer": "mercredi", "jeu": "jeudi", "ven": "vendredi"}


def nettoyer_numero(valeur):
    """D2, 2026/2 et D2026-002 deviennent D2026-002."""
    chiffres = re.fullmatch(r"(?:D?2026[-/]|D)(\d+)", str(valeur).strip())
    if chiffres is None:
        raise ValueError(f"Numéro de devis illisible : {valeur!r}")
    return f"D{ANNEE}-{int(chiffres.group(1)):03d}"


def nettoyer_date(valeur):
    """Accepte une date Excel, 11/10, 17-10-26 ou 17/02/2026 (jour avant mois)."""
    if isinstance(valeur, datetime):
        return valeur.date()
    morceaux = [int(m) for m in re.split(r"[-/]", str(valeur).strip())]
    jour, mois = morceaux[0], morceaux[1]
    annee = morceaux[2] if len(morceaux) == 3 else ANNEE
    if annee < 100:
        annee += 2000
    return date(annee, mois, jour)


def nettoyer_client(valeur):
    """MME PASQUIER devient Mme Pasquier."""
    nom = " ".join(str(valeur).split())
    return nom.title() if nom.isupper() else nom


def nettoyer_montant(valeur):
    """« 8 330€ » devient 8330.0."""
    return float(re.sub(r"[\s€]", "", str(valeur)).replace(",", "."))


def nettoyer_tva(valeur):
    """Renvoie 5.5, 10.0 ou 20.0, et None si le taux est inconnu."""
    taux = re.search(r"\d+(?:[.,]\d+)?", str(valeur))
    return float(taux.group().replace(",", ".")) if taux else None


def nettoyer_statut(valeur):
    if pd.isna(valeur):
        return "inconnu"
    return STATUTS[str(valeur).strip().lower()]


def lire_devis():
    """Lit l'onglet principal et retire les lignes vides."""
    brut = pd.read_excel(FICHIER_DEVIS, sheet_name="suivi devis 2026 (vrai)", header=1)
    return brut.dropna(subset=["N°"])


def nettoyer_devis():
    brut = lire_devis()
    propre = pd.DataFrame(
        {
            "numero": brut["N°"].map(nettoyer_numero),
            "date_devis": brut["date"].map(nettoyer_date),
            "client": brut["client"].map(nettoyer_client),
            "ville": brut["ville"],
            "objet": brut["objet"],
            "montant": brut["montant"].map(nettoyer_montant),
            "tva": brut["TVA?"].map(nettoyer_tva),
            "mention_rge": brut["TVA?"].astype(str).str.contains("RGE"),
            "statut": brut["statut"].map(nettoyer_statut),
            "relance": brut["relance"].notna() | (brut["statut"] == "relancé 2x"),
            "remarque": brut["remarque"],
        }
    )
    # La première ligne est la bonne : la copie est marquée DOUBLON et a perdu la relance.
    return propre.drop_duplicates(subset="numero", keep="first").reset_index(drop=True)


def nettoyer_planning():
    brut = pd.read_excel(FICHIER_PLANNING, header=1)
    return pd.DataFrame(
        {
            "semaine": brut["semaine"].str.removeprefix("S").astype(int),
            "jour": brut["jour"].str.lower().str[:3].map(JOURS),
            "equipe": brut["équipe"],
            "client": brut["client"].map(nettoyer_client),
            "ville": brut["adresse"],
            "ouvrage": brut["ouvrage"],
            "heures_prevues": brut["heures prévues"],
            "heures_reelles": brut["heures réelles"],
            "note": brut["note"],
        }
    )


def nettoyer_compta():
    # skiprows=1 : la première ligne est un avertissement, pas les titres.
    brut = pd.read_csv(
        FICHIER_COMPTA, sep=";", decimal=",", encoding="latin-1", skiprows=1, dtype={"CompteNum": str}
    )
    return pd.DataFrame(
        {
            "journal": brut["JournalCode"],
            "date_ecriture": pd.to_datetime(brut["EcritureDate"].astype(str), format="%Y%m%d").dt.date,
            "compte": brut["CompteNum"],
            "libelle_compte": brut["CompteLib"],
            "piece": brut["PieceRef"],
            "libelle": brut["EcritureLib"],
            "debit": brut["Debit"].fillna(0),
            "credit": brut["Credit"].fillna(0),
        }
    )


def nettoyer_accords():
    brut = pd.read_excel(FICHIER_REFERENTIEL, sheet_name="Accords_Fournisseurs")
    return pd.DataFrame(
        {
            "fournisseur": brut["Fournisseur"].str.strip(),
            "actif": brut["Accord_Actif"].str.strip().str.lower() == "oui",
            "remise_pct": brut["Remise_Negociee_Pct"],
            "date_fin": pd.to_datetime(brut["Date_Fin_Accord"]).dt.date,
        }
    )


if __name__ == "__main__":
    devis = nettoyer_devis()
    print(f"Devis lus : {len(lire_devis())}, devis uniques : {len(devis)}")
    print(f"Poses : {len(nettoyer_planning())}, écritures comptables : {len(nettoyer_compta())}")
    print(devis["statut"].value_counts().to_string())
