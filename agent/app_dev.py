"""Petite application pour tester le module agent seul, en attendant l'API principale.

    .venv/bin/python -m uvicorn agent.app_dev:app --reload
    puis http://localhost:8000/docs
"""

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import router

load_dotenv()

app = FastAPI(title="Copilote Ateliers Michel · module agent")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
