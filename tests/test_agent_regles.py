"""Règles métier et outils du référentiel : la partie qui doit être juste sans LLM."""

from datetime import date

import pytest

from agent.questions import OutilsReferentiel
from agent.referentiel import analyser_designation
from agent.regles import choisir_produit, determiner_tva

from .conftest import AUJOURDHUI


def test_referentiel_complet(ref):
    assert len(ref.produits) == 14
    assert len(ref.regles) == 9
    assert len(ref.accords) == 5


@pytest.mark.parametrize("texte, type_ouvrage, materiau, vantaux", [
    ("FENPVC2V", "fenetre", "pvc", 2),
    ("PF PVC", "porte_fenetre", "pvc", None),
    ("BAIE ALU 240", "baie_coulissante", "alu", None),
    ("VB-BOIS", "volet_battant", "bois", None),
    ("Volet roulant motorisé radio io caisson bloc-baie", "volet_roulant", None, None),
    ("Fenêtre alu 1 vantail", "fenetre", "alu", 1),
])
def test_analyser_designation(texte, type_ouvrage, materiau, vantaux):
    info = analyser_designation(texte)
    assert (info["type_ouvrage"], info["materiau"], info["vantaux"]) == (type_ouvrage, materiau, vantaux)


def test_choix_produit_pvc_oscillo(ref):
    assert choisir_produit(ref, type_ouvrage="fenetre", materiau="pvc", vantaux=1).produit.ref == "PVC-OSCILLO-015"
    assert choisir_produit(ref, type_ouvrage="fenetre", materiau="pvc", vantaux=2).produit.ref == "PVC-FEN-CONF-04"


def test_volet_battant_hors_catalogue(ref):
    assert choisir_produit(ref, type_ouvrage="volet_battant", materiau="bois").produit is None


def tva(ref, code_produit, **kw):
    p = ref.produit(code_produit)
    return determiner_tva(ref, type_ouvrage=p.type_ouvrage, produit=p, aujourd_hui=AUJOURDHUI, **kw)


def test_baie_alu_maison_1978_rge_baie(ref):
    d = tva(ref, "KL-BAIE-ALU-02", annee_construction=1978)
    assert (d.taux, d.code_regle, d.certitude) == (5.5, "RGE-BAIE-02", "certaine")


def test_volet_solaire_delta_r_pile_au_seuil_pas_eligible(ref):
    # Delta R 0,22 ; la règle exige > 0,22 strictement
    d = tva(ref, "VR-SOLAIRE-BUB-08", annee_construction=1990)
    assert (d.taux, d.code_regle) == (10.0, "TVA-RENO-STD-05")


def test_volet_electrique_eligible(ref):
    assert tva(ref, "VR-ELEC-SOMFY-09", annee_construction=1990).code_regle == "RGE-VOLET-04"


def test_logement_neuf_taux_normal(ref):
    d = tva(ref, "PVC-FEN-CONF-04", annee_construction=2025)
    assert (d.taux, d.code_regle) == (20.0, "TVA-NEUF-AGENC-06")


def test_local_professionnel_taux_normal(ref):
    assert tva(ref, "KL-FEN-ALU-01", usage="local_professionnel").taux == 20.0


def test_agencement_taux_normal(ref):
    assert tva(ref, "AGENC-DRESSING-10", annee_construction=1960).taux == 20.0


def test_age_inconnu_devient_hypothese(ref):
    d = tva(ref, "PVC-FEN-CONF-04")
    assert d.taux == 5.5 and d.certitude == "hypothese"


def test_seuil_lu_dans_le_referentiel(ref):
    """Si Bruno durcit le seuil RGE-FEN-01 dans son référentiel, la décision suit."""
    import copy
    ref2 = copy.deepcopy(ref)
    ref2.regle("RGE-FEN-01").seuil = "<= 1.20 W/m²K"
    p = ref2.produit("KL-FEN-ALU-01")  # Uw 1,30
    d = determiner_tva(ref2, type_ouvrage=p.type_ouvrage, produit=p, annee_construction=1978)
    assert d.code_regle == "TVA-RENO-STD-05"


def test_statut_accords(ref):
    assert ref.accord("K-Line").statut(AUJOURDHUI) == "expire_bientot"
    assert ref.accord("K-Line").statut(date(2026, 6, 1)) == "actif"
    assert ref.accord("Millet Portes & Fenêtres").statut(AUJOURDHUI) == "expire"


# Les 10 questions de Bruno : ce que les outils renvoient au LLM doit déjà contenir la bonne réponse.
def test_outils_repondent_aux_questions_de_bruno(ref):
    o = OutilsReferentiel(ref, AUJOURDHUI)
    assert o.tva_pour_produit("KL-BAIE-ALU-02", 1978)["code_regle"] == "RGE-BAIE-02"
    actifs = {a["fournisseur"] for a in o.accords_fournisseurs() if a["statut"] in ("actif", "expire_bientot")}
    assert actifs == {"K-Line", "Deceuninck", "Bubendorff", "Somfy / Bubendorff"}
    assert o.tva_pour_produit("VR-SOLAIRE-BUB-08")["taux"] == 10.0
    assert o.tva_pour_produit("AGENC-DRESSING-10")["taux"] == 20.0
    assert o.chercher_produits("porte d'entrée chêne massif")[0]["temps_pose_h"] == 5.0
    assert o.regles("ascenseur")[0]["majoration_temps_pct"] == 15.0
    assert o.chercher_produits("fenêtre pvc oscillo-battant")[0]["prix_vente_base_ht"] == 319.2
    assert o.accords_fournisseurs("Millet")[0]["statut"] == "expire"
    assert o.tva_pour_produit("PVC-FEN-CONF-04", 2025)["taux"] == 20.0
    kline = o.accords_fournisseurs("K-Line")[0]
    assert (kline["remise_pct"], kline["date_fin"]) == (8.0, "2026-12-31")
