"""Tests de l'API principale. Aucun secret necessaire."""

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app

client = TestClient(app)


def test_accueil():
    r = client.get("/")
    assert r.status_code == 200


def test_health_repond_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_ne_montre_aucun_secret(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "cle-secrete-de-test")
    monkeypatch.setenv("NEO4J_PASSWORD", "motdepasse-de-test")
    r = client.get("/health")
    assert "cle-secrete-de-test" not in r.text
    assert "motdepasse-de-test" not in r.text


@pytest.mark.parametrize("chemin", [
    "/api/dashboard",
    "/api/alertes",
    "/api/graphe/sante",
    "/api/agent/pre-devis",
    "/api/agent/questions",
])
def test_routes_de_l_equipe_branchees(chemin):
    chemins = client.get("/openapi.json").json()["paths"]
    assert chemin in chemins


def test_cors_autorise_le_front():
    r = client.options("/health", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "GET",
    })
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_refuse_un_site_inconnu():
    r = client.options("/health", headers={
        "Origin": "https://site-pirate.example",
        "Access-Control-Request-Method": "GET",
    })
    assert "access-control-allow-origin" not in r.headers


def test_referentiel_charge_sans_llm():
    r = client.get("/api/agent/referentiel/etat")
    assert r.status_code == 200
    assert r.json()["produits"] > 0


def test_dashboard_depuis_la_base_sql():
    r = client.get("/api/dashboard")
    assert r.status_code == 200