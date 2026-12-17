"""Fixtures communes. Aucun test n'appelle Gemini : on injecte un faux LLM qui renvoie
les fiches et factures attendues (agent/eval/*.json)."""

import json
from datetime import date
from pathlib import Path

import pytest

from agent.llm import Image, set_llm
from agent.referentiel import charger_excel
from agent.schemas import FactureExtraite, FicheChantier

EVAL = Path(__file__).resolve().parent.parent / "agent" / "eval"
DATA = Path(__file__).resolve().parent.parent / "data" / "3-Donnees-Ateliers-Michel-FICTIF"
AUJOURDHUI = date(2026, 12, 17)

FICHES = json.loads((EVAL / "fiches_attendues.json").read_text("utf-8"))["fiches"]
FACTURES = json.loads((EVAL / "factures_verite.json").read_text("utf-8"))["factures"]


class FauxLLM:
    """Renvoie des réponses préparées. `script_questions` : question -> (appels d'outils, texte)."""

    def __init__(self, fiche=None, facture=None, script_questions=None):
        self.fiche = fiche
        self.facture = facture
        self.script = script_questions or {}
        self.appels = 0

    def extraire(self, *, instructions, contenu, schema):
        self.appels += 1
        if schema is FicheChantier:
            return FicheChantier(**self.fiche)
        if schema is FactureExtraite:
            assert any(isinstance(c, Image) for c in contenu), "la facture doit être envoyée en image"
            return FactureExtraite(**self.facture)
        raise AssertionError(schema)

    def repondre_avec_outils(self, *, instructions, question, outils):
        self.appels += 1
        par_nom = {f.__name__: f for f in outils}
        appels, texte = self.script[question]
        for nom, args in appels:
            par_nom[nom](**args)
        return texte


@pytest.fixture(scope="session")
def ref():
    return charger_excel()


@pytest.fixture(autouse=True)
def stockage_temporaire(tmp_path, monkeypatch):
    monkeypatch.setenv("PRE_DEVIS_DIR", str(tmp_path / "pre_devis"))
    yield
    set_llm(None)
