"""Module 2 : question au référentiel (GraphRAG léger, en agent à outils).

Le LLM ne connaît pas le référentiel : il doit appeler les outils ci-dessous (lecture du graphe
ou de l'Excel, et règles TVA en code). Les sources renvoyées à l'interface sont celles que les
outils ont réellement consultées, pas celles que le modèle prétend citer.
"""

from __future__ import annotations

from datetime import date

from .llm import LLM, get_llm
from .referentiel import Referentiel, analyser_designation, get_referentiel, normaliser
from .regles import REGLE_RGE_PAR_TYPE, determiner_tva

INSTRUCTIONS_QUESTIONS = """Tu es le copilote de Bruno, menuisier RGE (Ateliers Michel).
Tu réponds à ses questions sur SON référentiel : produits, prix, fournisseurs, accords, règles RGE et TVA.
- Appelle toujours les outils avant de répondre ; n'utilise aucune connaissance extérieure.
- Pour un taux de TVA, utilise tva_pour_produit (le calcul est fait par le code, recopie-le).
- Si l'information n'est pas dans les résultats des outils, réponds : « Je ne trouve pas cette
  information dans le référentiel. » et dis ce qu'il faudrait ajouter.
- Réponse courte, en français, chiffres exacts. Termine par « Source : » suivi des codes de règles,
  références produits ou fournisseurs utilisés (ex. « Source : RGE-FEN-01, KL-FEN-ALU-01 »).
Date du jour : {date}."""


class OutilsReferentiel:
    """Outils exposés au LLM. Chaque appel enregistre les sources consultées."""

    def __init__(self, ref: Referentiel, aujourd_hui: date | None = None):
        self.ref = ref
        self.jour = aujourd_hui or date.today()
        self.sources: dict[str, dict] = {}
        self.appels: list[dict] = []

    def _note(self, nom: str, args: dict, resultat):
        self.appels.append({"outil": nom, "arguments": args})
        return resultat

    def _produit_court(self, p) -> dict:
        self.sources[p.ref] = self.ref.source_produit(p)
        return {"ref": p.ref, "designation": p.designation, "categorie": p.categorie,
                "fournisseur": p.fournisseur, "dimensions_standard": p.dimensions_standard,
                "prix_vente_base_ht": p.prix_vente_base_ht, "prix_achat_ht": p.prix_achat_ht,
                "coefficient_marge": p.coefficient_marge, "temps_pose_h": p.temps_pose_h,
                "taux_horaire_pose_ht": p.taux_horaire_pose_ht,
                "performance_thermique": p.coef_thermique, "source_catalogue": p.source_catalogue}

    # ---- outils (les docstrings et annotations sont lues par Gemini)

    def chercher_produits(self, recherche: str) -> list[dict]:
        """Cherche des produits du catalogue par mots-clés (ex. 'fenêtre pvc', 'baie alu', 'K-Line',
        'volet solaire'). Renvoie au plus 6 produits avec prix, fournisseur et performance thermique
        (Uw pour les menuiseries, Ud pour les portes, Delta R pour les volets)."""
        mots = [m for m in normaliser(recherche).replace("-", " ").split() if len(m) > 1]
        info = analyser_designation(recherche)
        scores = []
        for p in self.ref.produits:
            texte = normaliser(f"{p.ref} {p.categorie} {p.fournisseur} {p.designation}").replace("-", " ")
            s = sum(2 for m in mots if m in texte)
            if info["type_ouvrage"] != "autre" and p.type_ouvrage == info["type_ouvrage"]:
                s += 3
            if info["materiau"] and p.materiau == info["materiau"]:
                s += 2
            if s:
                scores.append((s, p))
        scores.sort(key=lambda x: -x[0])
        return self._note("chercher_produits", {"recherche": recherche},
                          [self._produit_court(p) for _, p in scores[:6]])

    def fiche_produit(self, ref_produit: str) -> dict:
        """Fiche complète d'un produit par sa référence (ex. 'KL-FEN-ALU-01') : prix, fournisseur,
        accord fournisseur en cours, règle RGE candidate."""
        p = self.ref.produit(ref_produit)
        if not p:
            return self._note("fiche_produit", {"ref_produit": ref_produit},
                              {"erreur": f"Référence {ref_produit} inconnue"})
        d = self._produit_court(p)
        acc = self.ref.accord(p.fournisseur)
        if acc:
            self.sources[f"accord:{acc.fournisseur}"] = self.ref.source_accord(acc)
        d["accord_fournisseur"] = acc.en_dict(self.jour) if acc else None
        d["regle_rge_candidate"] = REGLE_RGE_PAR_TYPE.get(p.type_ouvrage)
        return self._note("fiche_produit", {"ref_produit": ref_produit}, d)

    def tva_pour_produit(self, ref_produit: str, annee_construction: int = 0,
                         local_professionnel: bool = False) -> dict:
        """Calcule le taux de TVA d'un produit posé chez un client. annee_construction = 0 si inconnue
        (le logement est alors supposé avoir plus de 2 ans). local_professionnel = true pour un commerce
        ou un bureau. Renvoie le taux, le code de la règle, la justification et la mention à porter au devis."""
        p = self.ref.produit(ref_produit)
        args = {"ref_produit": ref_produit, "annee_construction": annee_construction,
                "local_professionnel": local_professionnel}
        if not p:
            return self._note("tva_pour_produit", args, {"erreur": f"Référence {ref_produit} inconnue"})
        self._produit_court(p)
        d = determiner_tva(self.ref, type_ouvrage=p.type_ouvrage, produit=p,
                           usage="local_professionnel" if local_professionnel else "logement",
                           annee_construction=annee_construction or None, aujourd_hui=self.jour)
        if d.code_regle and self.ref.regle(d.code_regle):
            self.sources[d.code_regle] = self.ref.source_regle(self.ref.regle(d.code_regle))
        return self._note("tva_pour_produit", args, {"ref_produit": p.ref, **d.en_dict()})

    def accords_fournisseurs(self, fournisseur: str = "") -> list[dict]:
        """Accords commerciaux avec les fournisseurs : remise négociée, date de fin et statut
        ('actif', 'expire_bientot' = fin dans moins de 30 jours, 'expire', 'inactif').
        Laisser fournisseur vide pour tous les accords."""
        accs = [self.ref.accord(fournisseur)] if fournisseur else self.ref.accords
        res = []
        for a in accs:
            if a:
                self.sources[f"accord:{a.fournisseur}"] = self.ref.source_accord(a)
                res.append(a.en_dict(self.jour))
        return self._note("accords_fournisseurs", {"fournisseur": fournisseur}, res)

    def regles(self, code_ou_mot_cle: str = "") -> list[dict]:
        """Règles RGE, TVA et majorations de pose. Filtre par code (ex. 'RGE-FEN-01') ou mot-clé
        (ex. 'ascenseur', 'porte', 'agencement'). Vide = toutes les règles."""
        cible = normaliser(code_ou_mot_cle)
        res = []
        for r in self.ref.regles:
            texte = normaliser(f"{r.code} {r.categorie} {r.condition} {r.mention_devis}")
            if not cible or cible in texte or all(m in texte for m in cible.split()):
                self.sources[r.code] = self.ref.source_regle(r)
                res.append(r.en_dict())
        return self._note("regles", {"code_ou_mot_cle": code_ou_mot_cle}, res)

    def liste(self):
        return [self.chercher_produits, self.fiche_produit, self.tva_pour_produit,
                self.accords_fournisseurs, self.regles]


def repondre(question: str, *, llm: LLM | None = None, ref: Referentiel | None = None,
             aujourd_hui: date | None = None) -> dict:
    llm = llm or get_llm()
    ref = ref or get_referentiel()
    outils = OutilsReferentiel(ref, aujourd_hui)
    texte = llm.repondre_avec_outils(
        instructions=INSTRUCTIONS_QUESTIONS.format(date=(aujourd_hui or date.today()).isoformat()),
        question=question, outils=outils.liste())
    consultees = list(outils.sources.values())
    # On garde en priorité les sources que la réponse cite ET que les outils ont vraiment lues.
    citees = [s for s in consultees if normaliser(s["id"]) in normaliser(texte)]
    return {
        "question": question,
        "reponse": texte,
        "sources": citees or consultees,
        "sources_verifiees": bool(citees),
        "outils_appeles": outils.appels,
        "referentiel": ref.origine,
        "sans_source": not outils.sources,  # l'interface peut afficher un avertissement
    }
