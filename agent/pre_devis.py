"""Module 1 : notes de chantier -> pré-devis chiffré, à valider par Bruno.

Partage des rôles :
1. le LLM lit les notes et remplit une FicheChantier (extraction structurée, aucun prix) ;
2. le code choisit les références, la TVA, les majorations et calcule les prix (regles.py) ;
3. Bruno valide ou corrige dans l'interface : tant que statut != 'valide', rien ne part chez le client.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime
from pathlib import Path

from .llm import LLM, get_llm
from .referentiel import Referentiel, get_referentiel
from .regles import (Majoration, arrondi, chiffrer_ligne, choisir_produit, determiner_tva, ecart_dimensions,
                     majoration_depose, majorations_chantier)
from .schemas import FicheChantier, OuvrageExtrait, ValidationPreDevis

INSTRUCTIONS_EXTRACTION = """Tu es l'assistant de Bruno, menuisier RGE (Ateliers Michel, Angers).
Tu reçois ses notes de chantier brutes (abréviations, fautes, mémo vocal transcrit).
Remplis la fiche JSON demandée. Règles :
- N'invente rien. Une information absente vaut null (ou "inconnu"). Ne donne JAMAIS de prix.
- Un ouvrage par type de menuiserie ; 'quantite' = nombre d'exemplaires identiques.
- 'citation' reprend mot pour mot le passage des notes.
- Abréviations : fen = fenêtre, 2v / 1v = 2 / 1 vantaux, pf = porte-fenêtre, VR = volet roulant,
  élec / Somfy / motorisé = motorisation électrique, PVC, alu = aluminium, RAL = couleur.
- "PE" est ambigu (porte d'entrée ou porte-fenêtre) : mets porte_entree ET ajoute une question.
- Une cote seule ("baie 240") est une largeur en cm. "115x125" = largeur x hauteur.
- "remplace ancienne...", "dépose ok" : depose_ancien_dormant = true pour l'ouvrage concerné.
- Année de construction donnée ("maison 1978") : renseigne annee_construction.
- Usage par ouvrage : logement par défaut si le chantier est une maison ou un appartement ;
  si une partie est un local commercial / professionnel et que la répartition est floue, mets
  "inconnu" et pose la question.
- 'questions_a_poser' : tout ce qui manque pour chiffrer (cotes, matériau, coloris, âge du
  logement, contact, point d'interrogation dans les notes...). Phrases courtes.
- 'elements_reportes' : ce que le client remet à plus tard ("on verra plus tard")."""


# --------------------------------------------------------------------------- construction

def _pct(x: float | None) -> str:
    return "?" if x is None else f"{x:g} %".replace(".", ",")


def _designation(o: OuvrageExtrait) -> str:
    noms = {"fenetre": "Fenêtre", "porte_fenetre": "Porte-fenêtre", "baie_coulissante": "Baie coulissante",
            "baie_galandage": "Baie à galandage", "porte_entree": "Porte d'entrée",
            "volet_roulant": "Volet roulant", "volet_battant": "Volets battants", "dressing": "Dressing",
            "bibliotheque": "Bibliothèque", "autre": "Ouvrage"}
    morceaux = [noms[o.type_ouvrage]]
    if o.materiau != "inconnu":
        morceaux.append(o.materiau.upper() if o.materiau == "pvc" else o.materiau)
    if o.vantaux:
        morceaux.append(f"{o.vantaux} vantail" if o.vantaux == 1 else f"{o.vantaux} vantaux")
    if o.motorisation in ("electrique", "solaire"):
        morceaux.append("motorisé" if o.motorisation == "electrique" else "solaire")
    if o.largeur_cm or o.hauteur_cm:
        morceaux.append(" x ".join(f"{d:g}" for d in (o.largeur_cm, o.hauteur_cm) if d) + " cm")
    if o.couleur:
        morceaux.append(o.couleur)
    return " ".join(morceaux)


def construire_pre_devis(fiche: FicheChantier, ref: Referentiel, *, notes: str = "",
                         aujourd_hui: date | None = None) -> dict:
    """Partie 100 % code : testable sans LLM."""
    jour = aujourd_hui or date.today()
    alertes: list[dict] = []
    sources: dict[str, dict] = {}

    def alerte(niveau: str, message: str):
        if not any(a["message"] == message for a in alertes):
            alertes.append({"niveau": niveau, "message": message})

    maj_chantier = majorations_chantier(ref, etage=fiche.etage, ascenseur=fiche.ascenseur,
                                        acces_difficile=fiche.acces_difficile,
                                        hyper_centre_ou_abf=fiche.hyper_centre_ou_abf)
    for m in maj_chantier:
        sources[m.code] = ref.source_regle(ref.regle(m.code))
        if m.certitude == "hypothese":
            alerte("attention", f"Majoration {m.code} (+{m.pct:g} % pose) appliquée pour « {m.motif} » : à confirmer.")

    lignes = []
    for i, o in enumerate(fiche.ouvrages):
        materiau = None if o.materiau == "inconnu" else o.materiau
        motorisation = o.motorisation if o.motorisation in ("electrique", "solaire") else None
        choix = choisir_produit(ref, type_ouvrage=o.type_ouvrage, materiau=materiau, vantaux=o.vantaux,
                                motorisation=motorisation, aujourd_hui=jour)
        p = choix.produit
        remarques = [r for r in choix.raisons if r.startswith("ATTENTION")]

        majs: list[Majoration] = list(maj_chantier)
        if o.depose_ancien_dormant:
            md = majoration_depose(ref)
            if md:
                majs.append(md)
                sources[md.code] = ref.source_regle(ref.regle(md.code))
                remarques.append(f"+{md.pct:g} % de pose pour dépose de l'ancien dormant ({md.code}) : "
                                 "à retirer si pose en rénovation")

        tva = determiner_tva(ref, type_ouvrage=o.type_ouvrage, produit=p, usage=o.usage,
                             annee_construction=fiche.annee_construction,
                             plus_de_2_ans=fiche.logement_plus_de_2_ans, aujourd_hui=jour)
        if tva.code_regle and ref.regle(tva.code_regle):
            sources[tva.code_regle] = ref.source_regle(ref.regle(tva.code_regle))

        ligne = {
            "index": i,
            "citation": o.citation,
            "designation": _designation(o),
            "quantite": o.quantite,
            "ref_produit": p.ref if p else None,
            "designation_catalogue": p.designation if p else None,
            "fournisseur": p.fournisseur if p else None,
            "alternatives": choix.alternatives,
            "taux_tva": tva.taux,
            "code_regle_tva": tva.code_regle,
            "justification_tva": tva.justification,
            "certitude_tva": tva.certitude,
            "majorations": [m.__dict__ for m in majs],
            "remarques": remarques,
            "a_completer": p is None,
        }
        if p:
            sources[p.ref] = ref.source_produit(p)
            ligne.update(chiffrer_ligne(p, o.quantite, majs, ref, jour))
            dim = ecart_dimensions(p, o.largeur_cm, o.hauteur_cm)
            if dim:
                remarques.append(dim)
            acc = ref.accord(p.fournisseur)
            if acc:
                sources[f"accord:{acc.fournisseur}"] = ref.source_accord(acc)
                st = acc.statut(jour)
                if st == "expire_bientot":
                    alerte("attention", f"Accord {acc.fournisseur} (-{acc.remise_pct:g} %) expire le "
                                        f"{acc.date_fin.isoformat()} : vérifier la date de commande.")
                elif st in ("expire", "inactif"):
                    alerte("attention", f"{acc.fournisseur} : pas d'accord actif, aucune remise appliquée.")
        else:
            ligne.update({"prix_fourniture_unitaire_ht": None, "heures_pose_unitaires": None,
                          "majoration_pose_pct": sum(m.pct for m in majs),
                          "cout_pose_unitaire_ht": None, "total_ligne_ht": None, "interne": None})
            alerte("bloquant", f"Ligne {i + 1} « {ligne['designation']} » hors catalogue : prix à saisir par Bruno.")
        for r in remarques:
            alerte("attention", f"Ligne {i + 1} : {r.removeprefix('ATTENTION : ')}.")
        if tva.certitude == "hypothese":
            alerte("attention", f"Ligne {i + 1} : TVA {_pct(tva.taux)} à confirmer. {tva.justification}")
        lignes.append(ligne)

    if not lignes:
        alerte("bloquant", "Aucun ouvrage reconnu dans les notes.")

    devis = {
        "id": uuid.uuid4().hex[:12],
        "statut": "brouillon",
        "cree_le": datetime.now().isoformat(timespec="seconds"),
        "notes": notes,
        "fiche": fiche.model_dump(),
        "lignes": lignes,
        "majorations_chantier": [m.__dict__ for m in maj_chantier],
        "questions": list(fiche.questions_a_poser),
        "elements_reportes": list(fiche.elements_reportes),
        "alertes": alertes,
        "sources": list(sources.values()),
        "validation": None,
        "referentiel": ref.origine,
    }
    recalculer(devis, ref)
    return devis


def recalculer(devis: dict, ref: Referentiel) -> None:
    """Totaux, ventilation de TVA, mentions obligatoires, contrôle budget."""
    par_taux: dict[float, float] = {}
    total_ht = 0.0
    mentions = []
    for l in devis["lignes"]:
        if l["total_ligne_ht"] is None:
            continue
        total_ht += l["total_ligne_ht"]
        par_taux[l["taux_tva"]] = par_taux.get(l["taux_tva"], 0.0) + l["total_ligne_ht"]
        r = ref.regle(l["code_regle_tva"] or "")
        if r and r.mention_devis and r.mention_devis not in mentions:
            mentions.append(r.mention_devis)
    for m in {m["code"] for l in devis["lignes"] for m in l["majorations"]}:
        r = ref.regle(m)
        if r and r.mention_devis not in mentions:
            mentions.append(r.mention_devis)

    tva = [{"taux": t, "base_ht": arrondi(b), "montant": arrondi(b * t / 100)} for t, b in sorted(par_taux.items())]
    total_tva = arrondi(sum(x["montant"] for x in tva))
    complet = all(l["total_ligne_ht"] is not None for l in devis["lignes"]) and bool(devis["lignes"])
    devis["totaux"] = {"total_ht": arrondi(total_ht), "tva": tva, "total_tva": total_tva,
                       "total_ttc": arrondi(total_ht + total_tva), "complet": complet}
    devis["mentions_devis"] = mentions
    if any((l["taux_tva"] or 20) < 20 for l in devis["lignes"]):
        mentions.append("Attestation simplifiée de TVA à taux réduit à faire signer par le client avant travaux.")

    budget = (devis.get("fiche") or {}).get("budget_max_ttc")
    devis["alertes"] = [a for a in devis["alertes"] if not a["message"].startswith("Budget client")]
    if budget and devis["totaux"]["total_ttc"] > budget:
        devis["alertes"].append({"niveau": "attention", "message":
                                 f"Budget client {budget:g} € TTC dépassé : pré-devis à "
                                 f"{devis['totaux']['total_ttc']:.2f} € TTC"
                                 + ("" if complet else " (hors lignes encore à chiffrer)") + "."})


def generer_pre_devis(notes: str, *, llm: LLM | None = None, ref: Referentiel | None = None,
                      aujourd_hui: date | None = None) -> dict:
    llm = llm or get_llm()
    ref = ref or get_referentiel()
    fiche = llm.extraire(instructions=INSTRUCTIONS_EXTRACTION, contenu=[notes], schema=FicheChantier)
    devis = construire_pre_devis(fiche, ref, notes=notes, aujourd_hui=aujourd_hui)
    sauvegarder(devis)
    return devis


# --------------------------------------------------------------------------- validation humaine

def valider(devis: dict, demande: ValidationPreDevis, ref: Referentiel | None = None) -> dict:
    """Bruno corrige puis valide. Refusé s'il reste une ligne sans prix."""
    ref = ref or get_referentiel()
    if devis["statut"] == "valide":
        raise ValueError("Ce pré-devis est déjà validé.")
    for c in sorted(demande.corrections, key=lambda c: -c.index):
        if not 0 <= c.index < len(devis["lignes"]):
            raise ValueError(f"Ligne {c.index} inexistante.")
        l = devis["lignes"][c.index]
        if c.supprimer:
            devis["lignes"].pop(c.index)
            continue
        if c.ref_produit:
            p = ref.produit(c.ref_produit)
            if not p:
                raise ValueError(f"Référence {c.ref_produit} absente du référentiel.")
            l.update({"ref_produit": p.ref, "designation_catalogue": p.designation, "fournisseur": p.fournisseur})
            from .regles import Majoration as M
            majs = [M(**m) for m in l["majorations"]]
            l.update(chiffrer_ligne(p, c.quantite or l["quantite"], majs, ref))
        if c.quantite is not None:
            l["quantite"] = c.quantite
        if c.prix_fourniture_unitaire_ht is not None:
            l["prix_fourniture_unitaire_ht"] = c.prix_fourniture_unitaire_ht
            l["cout_pose_unitaire_ht"] = l.get("cout_pose_unitaire_ht") or 0.0
        if c.taux_tva is not None:
            l["taux_tva"] = c.taux_tva
            l["code_regle_tva"] = None
            l["justification_tva"] = "Taux saisi par Bruno."
            l["certitude_tva"] = "valide_par_bruno"
        if l.get("prix_fourniture_unitaire_ht") is not None:
            l["total_ligne_ht"] = arrondi(l["quantite"] * (l["prix_fourniture_unitaire_ht"]
                                                           + (l.get("cout_pose_unitaire_ht") or 0.0)))
            l["a_completer"] = False
    for i, l in enumerate(devis["lignes"]):
        l["index"] = i
    devis["alertes"] = [a for a in devis["alertes"] if not a["message"].startswith("Ligne ")]
    recalculer(devis, ref)
    if not devis["totaux"]["complet"]:
        raise ValueError("Des lignes n'ont pas de prix : complétez-les avant de valider.")
    devis["statut"] = "valide"
    devis["validation"] = {"par": demande.valide_par, "le": datetime.now().isoformat(timespec="seconds"),
                           "commentaire": demande.commentaire,
                           "corrections": [c.model_dump() for c in demande.corrections]}
    sauvegarder(devis)
    return devis


# --------------------------------------------------------------------------- stockage simple
# Fichiers JSON : suffisant pour la démo. À remplacer par une table SQL (voir backend/).

def _dossier() -> Path:
    d = Path(os.getenv("PRE_DEVIS_DIR", Path(__file__).resolve().parent.parent / "var" / "pre_devis"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def sauvegarder(devis: dict) -> None:
    (_dossier() / f"{devis['id']}.json").write_text(json.dumps(devis, ensure_ascii=False, indent=2), "utf-8")


def charger(devis_id: str) -> dict | None:
    if not devis_id.isalnum():
        return None
    f = _dossier() / f"{devis_id}.json"
    return json.loads(f.read_text("utf-8")) if f.exists() else None


def lister() -> list[dict]:
    res = []
    for f in sorted(_dossier().glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        d = json.loads(f.read_text("utf-8"))
        res.append({"id": d["id"], "statut": d["statut"], "cree_le": d["cree_le"],
                    "client": d["fiche"].get("client"), "total_ttc": d["totaux"]["total_ttc"],
                    "complet": d["totaux"]["complet"]})
    return res
