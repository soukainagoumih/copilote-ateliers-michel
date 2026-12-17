"""Module 3 : lecture des factures fournisseurs scannées (LLM multimodal) + contrôles en code.

1. Gemini lit l'image et remplit une FactureExtraite (aucun calcul demandé au modèle) ;
2. le code vérifie les totaux, rapproche chaque ligne d'un produit du référentiel, compare
   le prix payé au prix d'achat catalogue et signale fournisseurs hors accord, avoirs, dates incohérentes.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from .llm import LLM, Image, get_llm
from .referentiel import Referentiel, analyser_designation, get_referentiel, normaliser
from .regles import arrondi, choisir_produit
from .schemas import FactureExtraite

INSTRUCTIONS_FACTURE = """Tu lis une facture fournisseur scannée (de travers, bruitée) adressée aux Ateliers Michel.
Recopie fidèlement, sans rien calculer ni corriger :
- fournisseur (en-tête), numéro, date (JJ/MM/AAAA) ;
- chaque ligne : référence fournisseur, désignation, quantité, prix unitaire HT
  (virgule décimale française -> nombre : '1548,72' = 1548.72) ;
- total HT, taux de TVA en %, montant de TVA, total TTC tels qu'imprimés ;
- tampons ou annotations manuscrites ('PAYÉ', 'voir avoir', 'payé chq 12/03'...).
Si un chiffre est illisible, mets null plutôt que deviner."""

TOLERANCE_EUROS = 0.05
SEUIL_ECART_PRIX_PCT = 15.0


def _date(txt: str | None) -> date | None:
    if not txt:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(txt.strip(), fmt).date()
        except ValueError:
            pass
    return None


def controler_facture(f: FactureExtraite, ref: Referentiel, *, fichier: str = "") -> dict:
    """Partie 100 % code : testable sans LLM."""
    alertes: list[dict] = []

    def alerte(niveau, message):
        alertes.append({"niveau": niveau, "message": message})

    # 1. Fournisseur connu du référentiel ?
    acc = ref.accord(f.fournisseur)
    fournisseurs_catalogue = {p.fournisseur for p in ref.produits}
    connu = acc is not None or any(normaliser(f.fournisseur) in normaliser(x) or normaliser(x) in normaliser(f.fournisseur)
                                   for x in fournisseurs_catalogue)
    if not connu:
        alerte("attention", f"Fournisseur « {f.fournisseur} » absent du référentiel : pas d'accord, "
                            "prix non comparables au tarif négocié.")
    elif acc and acc.statut(_date(f.date)) in ("expire", "inactif"):
        alerte("attention", f"Accord {acc.fournisseur} non actif à la date de la facture.")

    # 2. Lignes : calcul et rapprochement catalogue
    lignes = []
    somme = 0.0
    for i, l in enumerate(f.lignes):
        montant = arrondi(l.quantite * l.prix_unitaire_ht)
        somme += montant
        info = analyser_designation(f"{l.designation} {l.ref_fournisseur or ''}")
        choix = choisir_produit(ref, type_ouvrage=info["type_ouvrage"], materiau=info["materiau"],
                                vantaux=info["vantaux"], motorisation=info["motorisation"])
        p = choix.produit
        ligne = {"index": i, **l.model_dump(), "montant_ht": montant,
                 "ref_produit": p.ref if p else None,
                 "designation_catalogue": p.designation if p else None,
                 "prix_achat_catalogue_ht": p.prix_achat_ht if p else None,
                 "ecart_prix_pct": None, "remarques": [r for r in choix.raisons if r.startswith("ATTENTION")]}
        if p and p.prix_achat_ht:
            ecart = (l.prix_unitaire_ht - p.prix_achat_ht) / p.prix_achat_ht * 100
            ligne["ecart_prix_pct"] = round(ecart, 1)
            if abs(ecart) >= SEUIL_ECART_PRIX_PCT:
                alerte("attention", f"Ligne {i + 1} « {l.designation} » : {l.prix_unitaire_ht:.2f} € HT contre "
                                    f"{p.prix_achat_ht:.2f} € au catalogue {p.ref} ({ecart:+.0f} %).")
        if not p:
            alerte("info", f"Ligne {i + 1} « {l.designation} » : aucun produit équivalent au référentiel.")
        lignes.append(ligne)

    # 3. Cohérence des totaux imprimés
    somme = arrondi(somme)
    controles = {"somme_lignes_ht": somme, "total_ht_ok": None, "tva_ok": None, "ttc_ok": None}
    if f.total_ht is not None:
        controles["total_ht_ok"] = abs(somme - f.total_ht) <= TOLERANCE_EUROS
        if not controles["total_ht_ok"]:
            alerte("bloquant", f"Total HT imprimé {f.total_ht:.2f} € ≠ somme des lignes {somme:.2f} €.")
    if f.total_ht is not None and f.taux_tva_pct is not None and f.montant_tva is not None:
        attendu = arrondi(f.total_ht * f.taux_tva_pct / 100)
        controles["tva_ok"] = abs(attendu - f.montant_tva) <= TOLERANCE_EUROS
        if not controles["tva_ok"]:
            alerte("bloquant", f"TVA imprimée {f.montant_tva:.2f} € ≠ {attendu:.2f} € attendus.")
    if f.total_ht is not None and f.montant_tva is not None and f.total_ttc is not None:
        controles["ttc_ok"] = abs(f.total_ht + f.montant_tva - f.total_ttc) <= TOLERANCE_EUROS
        if not controles["ttc_ok"]:
            alerte("bloquant", f"TTC imprimé {f.total_ttc:.2f} € ≠ HT + TVA.")

    # 4. Annotations
    d_facture = _date(f.date)
    if f.date and not d_facture:
        alerte("attention", f"Date de facture illisible : « {f.date} ».")
    statut_paiement = "inconnu"
    for m in f.mentions_manuscrites:
        n = normaliser(m)
        if "avoir" in n:
            alerte("attention", f"Mention « {m} » : un avoir est attendu, ne pas payer le montant plein.")
        if "paye" in n:
            statut_paiement = "paye"
            md = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", m)
            if md and d_facture:
                annee = int(md.group(3)) if md.group(3) else d_facture.year
                annee += 2000 if annee < 100 else 0
                try:
                    d_paiement = date(annee, int(md.group(2)), int(md.group(1)))
                    if d_paiement < d_facture:
                        alerte("attention", f"Paiement noté le {d_paiement.strftime('%d/%m/%Y')}, avant la "
                                            f"facture du {f.date} : vérifier la date ou le rapprochement bancaire.")
                except ValueError:
                    pass

    return {
        "fichier": fichier,
        "extraction": f.model_dump(),
        "lignes": lignes,
        "controles": controles,
        "statut_paiement": statut_paiement,
        "fournisseur_dans_referentiel": connu,
        "alertes": alertes,
        "a_verifier_par_bruno": True,
    }


def lire_facture(image: bytes, *, mime_type: str = "image/jpeg", fichier: str = "",
                 llm: LLM | None = None, ref: Referentiel | None = None) -> dict:
    llm = llm or get_llm()
    ref = ref or get_referentiel()
    extraite = llm.extraire(instructions=INSTRUCTIONS_FACTURE,
                            contenu=[Image(image, mime_type), "Extrais cette facture."],
                            schema=FactureExtraite)
    return controler_facture(extraite, ref, fichier=fichier)


def lire_fichier(chemin: str | Path, **kw) -> dict:
    chemin = Path(chemin)
    mime = "image/png" if chemin.suffix.lower() == ".png" else "image/jpeg"
    return lire_facture(chemin.read_bytes(), mime_type=mime, fichier=chemin.name, **kw)
