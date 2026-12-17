"""Évaluation avec le VRAI Gemini (clé dans .env). Produit agent/eval/resultats.md.

    python -m agent.eval.lancer_eval            # tout
    python -m agent.eval.lancer_eval questions  # ou notes, factures

Mesure :
- questions : les 10 questions de Bruno -> réponse juste (mots attendus) ET source attendue renvoyée ;
- notes     : les 4 notes de chantier -> ouvrages extraits (type, matériau, quantité) vs fiche attendue ;
- factures  : les 6 scans -> champs lus (numéro, date, lignes, totaux) vs vérité relue à l'œil.
Chaque appel est chronométré.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from agent import factures, pre_devis, questions
from agent.llm import get_llm
from agent.referentiel import RACINE, get_referentiel, normaliser
from agent.schemas import FicheChantier

ICI = Path(__file__).resolve().parent
# Pause entre deux éléments évalués, pour rester sous le quota gratuit (15 appels / minute).
PAUSE_S = float(os.getenv("EVAL_PAUSE", "8"))
DATA = RACINE / "data" / "3-Donnees-Ateliers-Michel-FICTIF"


def charger(nom):
    return json.loads((ICI / nom).read_text("utf-8"))


def eval_questions(lignes: list[str]) -> tuple[int, int]:
    qs = charger("questions_bruno.json")["questions"]
    ok_total = 0
    lignes += ["## Questions au référentiel", "", "| # | Question | Réponse juste | Source attendue | Durée | Réponse |",
               "|---|---|---|---|---|---|"]
    for i, q in enumerate(qs, 1):
        print(f"  question {i}/{len(qs)}", flush=True)
        time.sleep(PAUSE_S)
        t0 = time.perf_counter()
        r = questions.repondre(q["question"])
        duree = time.perf_counter() - t0
        rep = normaliser(r["reponse"])
        juste = all(any(normaliser(m) in rep for m in groupe) for groupe in q["doit_contenir"])
        ids = {normaliser(s["id"]) for s in r["sources"]}
        source = all(normaliser(s) in ids for s in q["sources_attendues"])
        ok_total += juste and source
        texte = r["reponse"].replace("\n", " ").replace("|", "/")
        lignes.append(f"| {i} | {q['question']} | {'✅' if juste else '❌'} | {'✅' if source else '❌'} | "
                      f"{duree:.1f} s | {texte[:220]} |")
    lignes += ["", f"**Score : {ok_total}/{len(qs)}** (réponse juste ET source attendue)", ""]
    return ok_total, len(qs)


def eval_notes(lignes: list[str]) -> tuple[int, int]:
    attendues = charger("fiches_attendues.json")["fiches"]
    llm = get_llm()
    ok_total = n_total = 0
    lignes += ["## Notes de chantier -> fiche", "",
               "| Note | Ouvrages attendus | Ouvrages extraits | Corrects | Durée pré-devis complet |", "|---|---|---|---|---|"]
    for nom, att in attendues.items():
        notes = (DATA / "05-Notes-de-chantier" / nom).read_text("utf-8")
        time.sleep(PAUSE_S)
        t0 = time.perf_counter()
        fiche = llm.extraire(instructions=pre_devis.INSTRUCTIONS_EXTRACTION, contenu=[notes], schema=FicheChantier)
        pre_devis.construire_pre_devis(fiche, get_referentiel(), notes=notes)
        duree = time.perf_counter() - t0
        cle = lambda o: (o["type_ouvrage"], o["materiau"])
        # On compare par (type, matériau) la quantité totale : '4 fenêtres dont 1 cintrée' peut sortir en 1 ou 2 lignes.
        q_att, q_ext = Counter(), Counter()
        for o in att["ouvrages"]:
            q_att[cle(o)] += o["quantite"]
        for o in fiche.model_dump()["ouvrages"]:
            q_ext[cle(o)] += o["quantite"]
        corrects = sum(1 for k, v in q_att.items() if q_ext.get(k) == v)
        ok_total += corrects
        n_total += len(q_att)
        fmt = lambda c: ", ".join(f"{v}× {t} {m}" for (t, m), v in c.items())
        lignes.append(f"| {nom} | {fmt(q_att)} | {fmt(q_ext)} | {corrects}/{len(q_att)} | {duree:.1f} s |")
    lignes += ["", f"**Score : {ok_total}/{n_total}** groupes d'ouvrages (type, matériau, quantité) corrects", ""]
    return ok_total, n_total


def eval_factures(lignes: list[str]) -> tuple[int, int]:
    verite = charger("factures_verite.json")["factures"]
    ok_total = n_total = 0
    lignes += ["## Factures scannées", "", "| Facture | Champs justes | Durée | Erreurs |", "|---|---|---|---|"]
    for img in sorted((DATA / "03-Factures-fournisseurs-scannees").glob("*.jpg")):
        num = re.search(r"(\d{6,})", img.name).group(1)
        att = next(v for k, v in verite.items() if num in k)
        time.sleep(PAUSE_S)
        t0 = time.perf_counter()
        lu = factures.lire_fichier(img)["extraction"]
        duree = time.perf_counter() - t0
        erreurs = []

        def comparer(nom, a, b, egal=lambda a, b: a == b):
            nonlocal ok, n
            n += 1
            if a is not None and b is not None and egal(a, b):
                ok += 1
            else:
                erreurs.append(f"{nom}: lu {b!r}, attendu {a!r}")

        ok = n = 0
        proche = lambda a, b: abs(float(a) - float(b)) < 0.011
        comparer("fournisseur", normaliser(att["fournisseur"]).replace("'", ""),
                 normaliser(lu["fournisseur"]).replace("'", ""), lambda a, b: a in b or b in a)
        comparer("numero", att["numero"], lu["numero"])
        comparer("date", att["date"], lu["date"])
        for k in ("total_ht", "montant_tva", "total_ttc"):
            comparer(k, att[k], lu[k], proche)
        comparer("nb_lignes", len(att["lignes"]), len(lu["lignes"]))
        for la, ll in zip(att["lignes"], lu["lignes"]):
            comparer(f"qte {la['designation']}", la["quantite"], ll["quantite"], proche)
            comparer(f"PU {la['designation']}", la["prix_unitaire_ht"], ll["prix_unitaire_ht"], proche)
        comparer("mentions", bool(att["mentions_manuscrites"]), bool(lu["mentions_manuscrites"]))
        ok_total += ok
        n_total += n
        lignes.append(f"| {img.name} | {ok}/{n} | {duree:.1f} s | {'; '.join(erreurs) or '—'} |")
    lignes += ["", f"**Score : {ok_total}/{n_total}** champs lus correctement", ""]
    return ok_total, n_total


def main(parties: list[str]):
    load_dotenv(RACINE / ".env")
    llm = get_llm()
    lignes = [f"# Évaluation du module agent", "",
              f"- Date : {datetime.now():%d/%m/%Y %H:%M}", f"- Modèle : {getattr(llm, 'modele', '?')}",
              f"- Référentiel : {get_referentiel().origine}", ""]
    scores = {}
    for nom, fn in (("questions", eval_questions), ("notes", eval_notes), ("factures", eval_factures)):
        if not parties or nom in parties:
            scores[nom] = fn(lignes)
            print(f"{nom}: {scores[nom][0]}/{scores[nom][1]}", flush=True)
    (ICI / "resultats.md").write_text("\n".join(lignes), "utf-8")
    print(f"Rapport : {ICI / 'resultats.md'}")


if __name__ == "__main__":
    main(sys.argv[1:])
