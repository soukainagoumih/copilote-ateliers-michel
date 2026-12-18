from datetime import date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from backend import nettoyage, requetes
from backend.api import donnees
from backend.base import charger


@pytest.fixture(scope="module")
def moteur(tmp_path_factory):
    """Base temporaire : les tests ne touchent jamais la vraie base."""
    fichier = tmp_path_factory.mktemp("base") / "test.db"
    moteur = create_engine(f"sqlite:///{fichier.as_posix()}")
    charger(moteur)
    yield moteur
    moteur.dispose()


@pytest.mark.parametrize("brut", ["D2", "2026/2", "D2026-002"])
def test_numero(brut):
    assert nettoyage.nettoyer_numero(brut) == "D2026-002"


@pytest.mark.parametrize("brut", ["05/03", "05-03-26", "05/03/2026", datetime(2026, 3, 5)])
def test_date_jour_avant_mois(brut):
    assert nettoyage.nettoyer_date(brut) == date(2026, 3, 5)


@pytest.mark.parametrize("brut, attendu", [(7920, 7920), ("8 330€", 8330), ("3615 €", 3615)])
def test_montant(brut, attendu):
    assert nettoyage.nettoyer_montant(brut) == attendu


@pytest.mark.parametrize(
    "brut, attendu", [("5,5 RGE", 5.5), ("5.5%", 5.5), ("10%", 10), (20, 20), ("?", None), (float("nan"), None)]
)
def test_tva(brut, attendu):
    assert nettoyage.nettoyer_tva(brut) == attendu


def test_devis_propres():
    devis = nettoyage.nettoyer_devis()
    assert len(nettoyage.lire_devis()) == 98
    assert len(devis) == 95
    assert list(devis["numero"]) == [f"D2026-{n:03d}" for n in range(1, 96)]
    assert devis["client"].nunique() == 12
    assert devis["date_devis"].notna().all()
    assert set(devis["tva"].dropna()) == {5.5, 10, 20}


def test_base_chargee(moteur):
    with moteur.connect() as c:
        nombres = {t: c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in
                   ("client", "devis", "pose", "ecriture_compta", "accord_fournisseur")}
    assert nombres == {"client": 12, "devis": 95, "pose": 109, "ecriture_compta": 219,
                       "accord_fournisseur": 5}


def test_rechargement_sans_doublon(moteur):
    assert charger(moteur)["devis"] == 95
    assert requetes.dashboard(moteur)["nb_devis"] == 95


def test_dashboard_colle_avec_les_fichiers(moteur):
    devis = nettoyage.nettoyer_devis()
    signes = devis[devis["statut"] == "signé"]
    d = requetes.dashboard(moteur)
    assert d["nb_signes"] == len(signes) == 30
    assert d["montant_signe"] == signes["montant"].sum()
    assert sum(s["nombre"] for s in d["par_statut"]) == 95
    assert sum(m["montant"] for m in d["signe_par_mois"]) == d["montant_signe"]


def test_alertes_collent_avec_les_fichiers(moteur):
    devis, poses = nettoyage.nettoyer_devis(), nettoyage.nettoyer_planning()
    a = requetes.alertes(moteur, aujourd_hui=date(2026, 7, 1))

    en_cours = devis["statut"].isin(["envoyé", "relancé", "en attente"])
    anciens = devis["date_devis"] <= date(2026, 6, 1)
    assert {x["numero"] for x in a["devis_sans_reponse"]} == set(devis[en_cours & anciens]["numero"])

    sans_rge = (devis["tva"] == 5.5) & ~devis["mention_rge"] & (devis["statut"] != "perdu")
    assert {x["numero"] for x in a["tva_reduite_sans_rge"]} == set(devis[sans_rge]["numero"])

    assert len(a["heures_depassees"]) == (poses["heures_reelles"] > poses["heures_prevues"]).sum()


@pytest.mark.parametrize(
    "jour, attendu",
    [
        (date(2026, 5, 1), {}),
        (date(2026, 6, 30), {"Millet Portes & Fenêtres": "expire bientôt"}),
        (date(2026, 7, 1), {"Millet Portes & Fenêtres": "expiré"}),
        (
            date(2026, 12, 17),
            {
                "Millet Portes & Fenêtres": "expiré",
                "K-Line": "expire bientôt",
                "Deceuninck": "expire bientôt",
                "Bubendorff": "expire bientôt",
                "Somfy / Bubendorff": "expire bientôt",
            },
        ),
    ],
)
def test_accords_a_renouveler(moteur, jour, attendu):
    accords = requetes.alertes(moteur, aujourd_hui=jour)["accords_a_renouveler"]
    assert {a["fournisseur"]: a["etat"] for a in accords} == attendu


def test_routes(moteur, monkeypatch):
    monkeypatch.setattr(donnees, "connexion", lambda: moteur)
    app = FastAPI()
    app.include_router(donnees.router)
    client = TestClient(app)
    assert client.get("/dashboard").json()["nb_devis"] == 95
    assert set(client.get("/alertes").json()) == {
        "devis_sans_reponse", "tva_reduite_sans_rge", "heures_depassees", "accords_a_renouveler"
    }
