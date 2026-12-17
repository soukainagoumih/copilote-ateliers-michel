"""Tests du graphe de connaissances.

- Partie 1 (toujours lancée) : extraction Excel -> noeuds/relations, sans Neo4j.
- Partie 2 (intégration) : chargement et requêtes sur un vrai Neo4j. Lancée seulement si
  NEO4J_TEST_URI est défini, pour ne JAMAIS effacer la base Aura par erreur :

    docker run -d -p 7687:7687 -e NEO4J_AUTH=neo4j/motdepasse-test neo4j:5
    NEO4J_TEST_URI=bolt://localhost:7687 NEO4J_TEST_PASSWORD=motdepasse-test pytest tests/test_graphe.py
"""

import copy
import os
from datetime import date

import pytest

from agent.referentiel import Neo4jReferentiel
from agent.regles import determiner_tva
from graphe import extraction, requetes
from graphe.ontologie import TYPES_PAR_REGLE

AUJOURDHUI = date(2026, 12, 17)


@pytest.fixture(scope="module")
def donnees():
    return extraction.depuis_excel()


# --------------------------------------------------------------------------- 1. extraction

def test_volumes_du_referentiel(donnees):
    assert len(donnees["produits"]) == 14
    assert len(donnees["regles"]) == 9
    assert len(donnees["accords"]) == 5


def test_fournisseurs_referentiel_et_factures_separes(donnees):
    par_nom = {f["nom"]: f for f in donnees["fournisseurs"]}
    assert par_nom["K-Line"]["dans_referentiel"] is True
    for nom in ("KPRO Menuiseries", "MENUIZ'OUEST", "FENÊTRALU SAS"):
        assert par_nom[nom]["dans_referentiel"] is False
    # aucune équivalence inventée tant que le prof n'a pas répondu
    assert donnees["alias"] == []


def test_alias_vers_fournisseur_inconnu_refuse():
    ref = extraction.charger_excel()
    with pytest.raises(ValueError):
        extraction.construire(ref, [{"nom": "KPRO Menuiseries", "alias_de": "K-Lyne"}])


def test_regles_typees_et_seuils_lus(donnees):
    regles = {r["props"]["code"]: r for r in donnees["regles"]}
    volet = regles["RGE-VOLET-04"]["props"]
    assert (volet["type"], volet["grandeur"], volet["seuil_operateur"], volet["seuil_valeur"]) == \
        ("eligibilite_rge", "delta_r", ">", 0.22)
    assert regles["RGE-PORTE-03"]["props"]["grandeur"] == "ud"
    assert regles["RGE-FEN-01"]["props"]["grandeur"] == "uw"
    assert regles["MAJ-CHNT-DEPOSE-07"]["props"]["type"] == "majoration"
    assert regles["TVA-NEUF-AGENC-06"]["types"] == ["bibliotheque", "dressing"]
    assert regles["TVA-RENO-STD-05"]["types"] == []  # règle par défaut, pas de lien


def test_chaque_regle_rge_concerne_un_type(donnees):
    for r in donnees["regles"]:
        if r["props"]["type"] == "eligibilite_rge":
            assert TYPES_PAR_REGLE[r["props"]["code"]], r["props"]["code"]


def test_proprietes_attendues_par_agent(donnees):
    """Noms lus par agent/referentiel.py (Neo4jReferentiel) : contrat avec Samy."""
    attendus = {"ref", "categorie", "fournisseur", "designation", "dimensions_standard", "prix_achat_ht",
                "coefficient_marge", "prix_vente_base_ht", "temps_pose_h", "taux_horaire_pose_ht",
                "source_catalogue"}
    for p in donnees["produits"]:
        assert attendus <= set(p["props"])
    accord = donnees["accords"][0]
    assert {"actif", "remise_pct", "note"} <= set(accord["props"]) and accord["date_fin"]


def test_id_accord_stable():
    assert extraction.id_accord("Somfy / Bubendorff") == "ACCORD-SOMFY-BUBENDORFF"
    assert extraction.id_accord("Millet Portes & Fenêtres") == "ACCORD-MILLET-PORTES-FENETRES"


# --------------------------------------------------------------------------- 2. intégration Neo4j

integration = pytest.mark.skipif(not os.getenv("NEO4J_TEST_URI"), reason="NEO4J_TEST_URI non défini")


@pytest.fixture(scope="module")
def graphe(donnees):
    from graphe.chargement import charger
    from graphe.connexion import Graphe

    g = Graphe(os.environ["NEO4J_TEST_URI"], os.getenv("NEO4J_TEST_USERNAME", "neo4j"),
               os.environ["NEO4J_TEST_PASSWORD"])
    g.ecrire("MATCH (n) DETACH DELETE n")
    charger(g, donnees)
    yield g
    charger(g, donnees)  # remet le graphe propre après les tests qui le modifient
    g.fermer()


@integration
def test_chargement_idempotent(graphe, donnees):
    from graphe.chargement import charger, resume

    avant = resume(graphe)
    assert charger(graphe, donnees) == avant
    assert avant["produits"] == 14 and avant["fournisseurs"] == 9 and avant["accords"] == 5


@integration
def test_agent_lit_le_graphe_comme_l_excel(graphe, ref, monkeypatch):
    monkeypatch.setenv("NEO4J_URI", os.environ["NEO4J_TEST_URI"])
    monkeypatch.setenv("NEO4J_USERNAME", os.getenv("NEO4J_TEST_USERNAME", "neo4j"))
    monkeypatch.setenv("NEO4J_PASSWORD", os.environ["NEO4J_TEST_PASSWORD"])
    depuis_graphe = Neo4jReferentiel.charger()
    assert depuis_graphe.origine == "neo4j"
    assert sorted(depuis_graphe.produits, key=lambda p: p.ref) == sorted(ref.produits, key=lambda p: p.ref)
    assert sorted(depuis_graphe.regles, key=lambda r: r.code) == sorted(ref.regles, key=lambda r: r.code)
    assert sorted(depuis_graphe.accords, key=lambda a: a.fournisseur) == \
        sorted(ref.accords, key=lambda a: a.fournisseur)


@integration
def test_tva_identique_au_module_agent(graphe, ref):
    for p in ref.produits:
        attendu = determiner_tva(ref, type_ouvrage=p.type_ouvrage, produit=p, plus_de_2_ans=True)
        tva = requetes.regles_produit(graphe, p.ref)["tva"]
        assert (tva["code_regle"], tva["taux"]) == (attendu.code_regle, attendu.taux), p.ref


@integration
def test_volet_solaire_a_022_non_eligible(graphe):
    r = requetes.regles_produit(graphe, "VR-SOLAIRE-BUB-08")
    volet = next(x for x in r["regles"] if x["code"] == "RGE-VOLET-04")
    assert volet["respecte"] is False
    assert (r["tva"]["code_regle"], r["tva"]["taux"]) == ("TVA-RENO-STD-05", 10.0)
    assert {"RGE-VOLET-04", "TVA-RENO-STD-05"} <= {s["id"] for s in r["sources"]}


@integration
def test_produit_inconnu(graphe):
    assert requetes.regles_produit(graphe, "NEXISTE-PAS") is None
    assert requetes.prix_produit(graphe, "NEXISTE-PAS") is None


@integration
def test_prix_avec_remise_accord(graphe):
    r = requetes.prix_produit(graphe, "KL-BAIE-ALU-02", AUJOURDHUI)
    assert r["accord"]["statut"] == "expire_bientot" and r["remise_appliquee_pct"] == 8.0
    assert r["prix_achat_remise_ht"] == 901.6
    # après le 31/12, l'accord K-Line ne s'applique plus
    assert requetes.prix_produit(graphe, "KL-BAIE-ALU-02", date(2027, 1, 2))["remise_appliquee_pct"] == 0.0
    # Millet : accord expiré, pas de remise
    assert requetes.prix_produit(graphe, "BOIS-FEN-MELEZE-13", AUJOURDHUI)["remise_appliquee_pct"] == 0.0


@integration
def test_alertes_accords(graphe):
    alertes = {a["fournisseur"]: a for a in requetes.alertes_accords(graphe, AUJOURDHUI)}
    assert len(alertes) == 5
    assert alertes["Millet Portes & Fenêtres"]["statut"] == "expire"
    assert alertes["K-Line"]["statut"] == "expire_bientot" and alertes["K-Line"]["jours_restants"] == 14
    assert len(alertes["K-Line"]["produits"]) == 4
    assert "31/12/2026" in alertes["K-Line"]["message"]
    # au 1er novembre, seuls Millet (expiré) apparaît : les autres sont à plus de 30 jours
    assert [a["fournisseur"] for a in requetes.alertes_accords(graphe, date(2026, 11, 1))] == \
        ["Millet Portes & Fenêtres"]


@integration
def test_fournisseurs_des_factures(graphe):
    kpro = requetes.resoudre_fournisseur(graphe, "Kpro menuiseries")
    assert kpro["trouve"] == "KPRO Menuiseries" and kpro["dans_referentiel"] is False
    assert kpro["alias_de"] is None and kpro["accord"] is None
    assert requetes.resoudre_fournisseur(graphe, "k-line")["accord"] == "ACCORD-K-LINE"
    assert requetes.resoudre_fournisseur(graphe, "Inconnu SA")["trouve"] is None
    assert requetes.produits_du_type(graphe, "volet_battant") == []  # hors catalogue


@integration
def test_alias_confirme_et_purge(graphe, donnees):
    from graphe.chargement import charger

    modifie = copy.deepcopy(donnees)
    modifie["alias"] = [{"nom": "KPRO Menuiseries", "alias_de": "K-Line"}]
    modifie["produits"] = [p for p in modifie["produits"] if p["props"]["ref"] != "PVC-OSCILLO-015"]
    bilan = charger(graphe, modifie)
    assert bilan["produits"] == 13
    kpro = requetes.resoudre_fournisseur(graphe, "KPRO Menuiseries")
    assert kpro["alias_de"] == "K-Line" and kpro["accord"] == "ACCORD-K-LINE"
    assert charger(graphe, donnees)["produits"] == 14
    assert requetes.resoudre_fournisseur(graphe, "KPRO Menuiseries")["alias_de"] is None


@integration
def test_routes(graphe, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from graphe.routes import get_graphe, router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_graphe] = lambda: graphe
    client = TestClient(app)
    assert client.get("/graphe/sante").json()["produits"] == 14
    assert client.get("/graphe/produits/VR-SOLAIRE-BUB-08/regles").json()["tva"]["taux"] == 10.0
    assert client.get("/graphe/produits/XXX/prix").status_code == 404
    assert len(client.get("/graphe/alertes/accords", params={"aujourd_hui": "2026-12-17"}).json()) == 5
