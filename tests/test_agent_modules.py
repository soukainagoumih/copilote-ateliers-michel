"""Pré-devis, factures, questions et routes, avec un faux LLM."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent import factures, pre_devis, questions
from agent.llm import set_llm
from agent.routes import router
from agent.schemas import FactureExtraite, FicheChantier, ValidationPreDevis

from .conftest import AUJOURDHUI, DATA, FACTURES, FICHES, FauxLLM


def devis_de(note, ref):
    return pre_devis.construire_pre_devis(FicheChantier(**FICHES[note]), ref, aujourd_hui=AUJOURDHUI)


# ------------------------------------------------------------------ pré-devis

def test_gaudin(ref):
    d = devis_de("note_01.txt", ref)
    refs = [l["ref_produit"] for l in d["lignes"]]
    assert refs == ["KL-BAIE-ALU-02", "PVC-FEN-CONF-04", "VR-ELEC-SOMFY-09"]
    assert {l["code_regle_tva"] for l in d["lignes"]} == {"RGE-BAIE-02", "RGE-FEN-01", "RGE-VOLET-04"}
    baie = d["lignes"][0]
    # 4,5 h x (1 + 15 % accès + 25 % dépose) x 55 €
    assert baie["cout_pose_unitaire_ht"] == pytest.approx(4.5 * 1.40 * 55)
    assert any("240" in r for r in baie["remarques"]), "baie de 240 hors standard : prix à ajuster"
    assert d["statut"] == "brouillon"
    t = d["totaux"]
    assert t["total_ht"] == pytest.approx(sum(l["total_ligne_ht"] for l in d["lignes"]))
    assert t["total_ttc"] == pytest.approx(t["total_ht"] + t["total_tva"])


def test_pasquier_majoration_etage(ref):
    d = devis_de("note_02.txt", ref)
    assert [m["code"] for m in d["majorations_chantier"]] == ["MAJ-CHNT-ACCES-08"]
    assert all(l["heures_pose_unitaires"] == pytest.approx(2.0 * 1.15) for l in d["lignes"])
    assert d["totaux"]["total_ttc"] < 6000  # sous le budget, pas d'alerte budget
    assert not any(a["message"].startswith("Budget") for a in d["alertes"])


def test_budget_depasse(ref):
    fiche = dict(FICHES["note_02.txt"], budget_max_ttc=1000)
    d = pre_devis.construire_pre_devis(FicheChantier(**fiche), ref, aujourd_hui=AUJOURDHUI)
    assert any(a["message"].startswith("Budget client") for a in d["alertes"])


def test_tilleuls_vantail_et_hypotheses(ref):
    d = devis_de("note_03.txt", ref)
    assert d["lignes"][0]["ref_produit"] == "KL-FEN-ALU-01"
    assert any("1 vantail" in r for r in d["lignes"][0]["remarques"])
    assert all(l["certitude_tva"] == "hypothese" for l in d["lignes"])


def test_rouxel_ligne_hors_catalogue_bloque_validation(ref):
    d = devis_de("note_04.txt", ref)
    assert d["lignes"][1]["ref_produit"] is None
    assert d["totaux"]["complet"] is False
    assert any(a["niveau"] == "bloquant" for a in d["alertes"])
    assert d["elements_reportes"]
    with pytest.raises(ValueError):
        pre_devis.valider(d, ValidationPreDevis(valide_par="Bruno"), ref)
    # Bruno saisit le prix des volets battants (pose comprise) et 4 exemplaires
    v = pre_devis.valider(d, ValidationPreDevis(valide_par="Bruno", corrections=[
        {"index": 1, "quantite": 4, "prix_fourniture_unitaire_ht": 390.0}]), ref)
    assert v["statut"] == "valide"
    assert v["lignes"][1]["total_ligne_ht"] == 1560.0
    assert v["totaux"]["complet"]


def test_mentions_et_attestation(ref):
    d = devis_de("note_01.txt", ref)
    assert any("Attestation" in m for m in d["mentions_devis"])
    assert any("278-0 bis A" in m for m in d["mentions_devis"])


def test_generer_pre_devis_sauvegarde(ref):
    texte = (DATA / "05-Notes-de-chantier" / "note_01.txt").read_text("utf-8")
    d = pre_devis.generer_pre_devis(texte, llm=FauxLLM(fiche=FICHES["note_01.txt"]), ref=ref)
    assert pre_devis.charger(d["id"])["id"] == d["id"]
    assert pre_devis.lister()[0]["client"] == "Gaudin"


# ------------------------------------------------------------------ factures

@pytest.mark.parametrize("nom", sorted(FACTURES))
def test_totaux_des_6_factures_coherents(nom, ref):
    c = factures.controler_facture(FactureExtraite(**FACTURES[nom]), ref)
    assert c["controles"]["total_ht_ok"] and c["controles"]["tva_ok"] and c["controles"]["ttc_ok"]


def test_facture_fausse_detectee(ref):
    f = dict(FACTURES["scan_DOC_20260156.jpg"], total_ht=9000.0)
    c = factures.controler_facture(FactureExtraite(**f), ref)
    assert c["controles"]["total_ht_ok"] is False
    assert any(a["niveau"] == "bloquant" for a in c["alertes"])


def test_facture_kpro_paiement_avant_facture(ref):
    c = factures.controler_facture(FactureExtraite(**FACTURES["scan_Numérisation_20260695.jpg"]), ref)
    assert c["fournisseur_dans_referentiel"] is False
    assert c["statut_paiement"] == "paye"
    assert any("avant la facture" in a["message"] for a in c["alertes"])


def test_facture_avoir_et_rapprochement(ref):
    c = factures.controler_facture(FactureExtraite(**FACTURES["scan_DOC_20260452.jpg"]), ref)
    assert any("avoir" in a["message"] for a in c["alertes"])
    assert [l["ref_produit"] for l in c["lignes"]][:3] == ["KL-FEN-ALU-01", "PVC-PORTE-FEN-05", "VR-ELEC-SOMFY-09"]


def test_lire_facture_envoie_image(ref):
    img = next((DATA / "03-Factures-fournisseurs-scannees").glob("*20260156.jpg"))
    c = factures.lire_fichier(img, llm=FauxLLM(facture=FACTURES["scan_DOC_20260156.jpg"]), ref=ref)
    assert c["extraction"]["numero"] == "FA4288"


# ------------------------------------------------------------------ questions

def test_sources_viennent_des_outils(ref):
    q = "Quelle TVA pour la baie alu des Gaudin ?"
    llm = FauxLLM(script_questions={q: (
        [("chercher_produits", {"recherche": "baie alu"}),
         ("tva_pour_produit", {"ref_produit": "KL-BAIE-ALU-02", "annee_construction": 1978})],
        "5,5 % : Uw 1,40 ≤ 1,40. Source : RGE-BAIE-02, KL-BAIE-ALU-02")})
    r = questions.repondre(q, llm=llm, ref=ref, aujourd_hui=AUJOURDHUI)
    assert {s["id"] for s in r["sources"]} == {"RGE-BAIE-02", "KL-BAIE-ALU-02"}
    assert r["sources_verifiees"]


def test_source_inventee_ignoree(ref):
    q = "Question piège"
    llm = FauxLLM(script_questions={q: ([], "C'est 7 %. Source : RGE-INVENTEE-99")})
    r = questions.repondre(q, llm=llm, ref=ref)
    assert r["sources"] == [] and r["sans_source"]


# ------------------------------------------------------------------ routes

@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_route_pre_devis_puis_validation(client):
    set_llm(FauxLLM(fiche=FICHES["note_02.txt"]))
    r = client.post("/agent/pre-devis", json={"notes": "Pasquier - appart 3e étage SANS ascenseur"})
    assert r.status_code == 200
    d = r.json()
    assert client.get(f"/agent/pre-devis/{d['id']}").json()["statut"] == "brouillon"
    v = client.post(f"/agent/pre-devis/{d['id']}/valider", json={"valide_par": "Bruno"})
    assert v.status_code == 200 and v.json()["statut"] == "valide"
    assert client.post(f"/agent/pre-devis/{d['id']}/valider", json={"valide_par": "Bruno"}).status_code == 422


def test_route_facture_upload(client):
    set_llm(FauxLLM(facture=FACTURES["scan_IMG_20260569.jpg"]))
    img = next((DATA / "03-Factures-fournisseurs-scannees").glob("*20260569.jpg"))
    r = client.post("/agent/factures", files={"fichier": (img.name, img.read_bytes(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["controles"]["total_ht_ok"]
    assert client.post("/agent/factures", files={"fichier": ("x.txt", b"x", "text/plain")}).status_code == 415


def test_sans_cle_gemini_503(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    set_llm(None)
    r = client.post("/agent/questions", json={"question": "Quelle TVA ?"})
    assert r.status_code == 503 and "GEMINI_API_KEY" in r.json()["detail"]


def test_routes_demo(client):
    assert len(client.get("/agent/notes-exemples").json()) == 4
    assert len(client.get("/agent/factures/exemples").json()) == 6
    assert client.get("/agent/referentiel/etat").json()["produits"] == 14
