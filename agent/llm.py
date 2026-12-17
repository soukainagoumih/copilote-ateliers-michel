"""Client LLM (Gemini) derrière une petite interface, pour pouvoir le remplacer par un faux en test.

Deux usages seulement :
- extraire(...)              : sortie JSON forcée par un schéma Pydantic (notes, factures en image) ;
- repondre_avec_outils(...)  : le modèle appelle des fonctions Python (outils) puis rédige sa réponse.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


@dataclass
class Image:
    donnees: bytes
    mime_type: str = "image/jpeg"


class LLM(Protocol):
    def extraire(self, *, instructions: str, contenu: list[str | Image], schema: type[T]) -> T: ...

    def repondre_avec_outils(self, *, instructions: str, question: str,
                             outils: list[Callable]) -> str: ...


class LLMIndisponible(RuntimeError):
    """Clé absente, quota dépassé, réseau... : l'API renvoie une 503 lisible."""


ESSAIS_QUOTA = 4          # nouvelles tentatives après une erreur 429 (quota gratuit dépassé)
ATTENTE_MAX_S = 65        # Google indique le délai à attendre, plafonné ici


def _delai_quota(erreur: Exception) -> float:
    """Délai conseillé par Google ('Please retry in 52.9s'), sinon 30 s."""
    m = re.search(r"retry in ([\d.]+)s", str(erreur))
    return min(float(m.group(1)) + 2 if m else 30.0, ATTENTE_MAX_S)


class GeminiLLM:
    def __init__(self, api_key: str | None = None, modele: str | None = None):
        from google import genai

        cle = api_key or os.getenv("GEMINI_API_KEY")
        if not cle:
            raise LLMIndisponible("GEMINI_API_KEY manquante dans .env")
        self.client = genai.Client(api_key=cle)
        self.modele = modele or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    def _appeler(self, **kwargs):
        """generate_content, en attendant puis réessayant si le quota par minute est dépassé."""
        for essai in range(ESSAIS_QUOTA + 1):
            try:
                return self.client.models.generate_content(model=self.modele, **kwargs)
            except Exception as e:
                quota = getattr(e, "code", None) == 429 or "RESOURCE_EXHAUSTED" in str(e)
                if not quota or essai == ESSAIS_QUOTA:
                    raise LLMIndisponible(f"Appel Gemini impossible : {e}") from e
                attente = _delai_quota(e)
                print(f"[agent] Quota Gemini dépassé, nouvel essai dans {attente:.0f} s...", flush=True)
                time.sleep(attente)

    def _parts(self, contenu: list[str | Image]):
        from google.genai import types

        return [types.Part.from_bytes(data=c.donnees, mime_type=c.mime_type) if isinstance(c, Image)
                else types.Part.from_text(text=c) for c in contenu]

    def extraire(self, *, instructions: str, contenu: list[str | Image], schema: type[T]) -> T:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=instructions,
            response_mime_type="application/json",
            response_schema=schema,
        )
        derniere_erreur = None
        for _ in range(2):  # une relance si le JSON ne valide pas
            rep = self._appeler(contents=self._parts(contenu), config=config)
            if isinstance(rep.parsed, schema):
                return rep.parsed
            try:
                return schema.model_validate_json(rep.text or "")
            except ValidationError as e:
                derniere_erreur = e
        raise LLMIndisponible(f"Réponse Gemini non conforme au schéma : {derniere_erreur}")

    def repondre_avec_outils(self, *, instructions: str, question: str, outils: list[Callable]) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=instructions,
            tools=outils,  # le SDK appelle lui-même les fonctions Python demandées par le modèle
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=8),
        )
        rep = self._appeler(contents=question, config=config)
        return (rep.text or "").strip()


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = GeminiLLM()
    return _llm


def set_llm(llm: LLM | None) -> None:
    """Pour les tests : injecter un faux LLM."""
    global _llm
    _llm = llm
