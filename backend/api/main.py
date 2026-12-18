"""Application FastAPI principale : regroupe les routes de tous les modules.

Lancer en local (a la racine du projet) :
    .venv\\Scripts\\python -m uvicorn backend.api.main:app --reload
puis ouvrir http://127.0.0.1:8000/docs
"""

import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent.routes import router as agent_router
from backend.api.donnees import router as donnees_router
from graphe.routes import router as graphe_router

load_dotenv()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
ORIGINES = [u.strip().rstrip("/") for u in FRONTEND_URL.split(",") if u.strip()]

app = FastAPI(
    title="Copilote Ateliers Michel",
    version="1.0.0",
    description="API du copilote de Bruno : tableau de bord, alertes, graphe, pre-devis et questions.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINES,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["systeme"])
def accueil():
    return {"message": "API du copilote des Ateliers Michel", "documentation": "/docs"}


@app.get("/health", tags=["systeme"])
def health():
    return {
        "status": "ok",
        "env": os.getenv("APP_ENV", "local"),
        "services": {
            "base_sql": "neon" if os.getenv("DATABASE_URL") else "sqlite_local",
            "graphe_neo4j": bool(os.getenv("NEO4J_URI") and os.getenv("NEO4J_PASSWORD")),
            "llm_gemini": bool(os.getenv("GEMINI_API_KEY")),
        },
    }


app.include_router(donnees_router, prefix="/api")  # Soukaina
app.include_router(graphe_router, prefix="/api")   # Hocine
app.include_router(agent_router, prefix="/api")    # Samy