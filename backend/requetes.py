"""Requêtes SQL du tableau de bord et des alertes."""

from datetime import date, timedelta

from sqlalchemy import Date, bindparam, text

JOURS_SANS_REPONSE = 30

TOTAUX = text("""
    SELECT COUNT(*) AS nb_devis,
           SUM(CASE WHEN statut = 'signé' THEN 1 ELSE 0 END) AS nb_signes,
           SUM(CASE WHEN statut = 'perdu' THEN 1 ELSE 0 END) AS nb_perdus,
           SUM(CASE WHEN statut IN ('envoyé', 'relancé', 'en attente') THEN 1 ELSE 0 END) AS nb_en_cours,
           SUM(CASE WHEN statut = 'signé' THEN montant ELSE 0 END) AS montant_signe,
           SUM(CASE WHEN statut IN ('envoyé', 'relancé', 'en attente') THEN montant ELSE 0 END)
               AS montant_en_cours
    FROM devis
""")

PAR_STATUT = text("""
    SELECT statut, COUNT(*) AS nombre, SUM(montant) AS montant
    FROM devis
    GROUP BY statut
    ORDER BY nombre DESC, statut
""")

SIGNE_PAR_MOIS = text("""
    SELECT SUBSTR(CAST(date_devis AS VARCHAR(10)), 1, 7) AS mois,
           COUNT(*) AS nombre,
           SUM(montant) AS montant
    FROM devis
    WHERE statut = 'signé'
    GROUP BY SUBSTR(CAST(date_devis AS VARCHAR(10)), 1, 7)
    ORDER BY mois
""")

SANS_REPONSE = text("""
    SELECT d.numero, c.nom AS client, d.date_devis, d.montant, d.statut, d.relance
    FROM devis d
    JOIN client c ON c.id = d.client_id
    WHERE d.statut IN ('envoyé', 'relancé', 'en attente')
      AND d.date_devis <= :limite
    ORDER BY d.date_devis, d.numero
""").bindparams(bindparam("limite", type_=Date))

TVA_SANS_RGE = text("""
    SELECT d.numero, c.nom AS client, d.montant, d.statut
    FROM devis d
    JOIN client c ON c.id = d.client_id
    WHERE d.tva = 5.5
      AND d.mention_rge = FALSE
      AND d.statut <> 'perdu'
    ORDER BY d.numero
""")

HEURES_DEPASSEES = text("""
    SELECT p.semaine, p.jour, p.equipe, c.nom AS client, p.ouvrage,
           p.heures_prevues, p.heures_reelles,
           p.heures_reelles - p.heures_prevues AS depassement
    FROM pose p
    JOIN client c ON c.id = p.client_id
    WHERE p.heures_reelles > p.heures_prevues
    ORDER BY depassement DESC, p.semaine, p.id
""")

NOMBRES = {"montant", "heures_prevues", "heures_reelles", "depassement"}


def _lignes(c, requete, **parametres):
    """Même format de réponse avec PostgreSQL et SQLite."""
    resultat = []
    for ligne in c.execute(requete, parametres).mappings():
        ligne = dict(ligne)
        for cle in NOMBRES & ligne.keys():
            ligne[cle] = float(ligne[cle])
        if "date_devis" in ligne:
            ligne["date_devis"] = str(ligne["date_devis"])
        if "relance" in ligne:
            ligne["relance"] = bool(ligne["relance"])
        resultat.append(ligne)
    return resultat


def _pourcentage(partie, total):
    return round(100 * partie / total, 1) if total else None


def dashboard(moteur):
    with moteur.connect() as c:
        t = c.execute(TOTAUX).mappings().one()
        return {
            "nb_devis": t["nb_devis"],
            "nb_signes": t["nb_signes"] or 0,
            "nb_perdus": t["nb_perdus"] or 0,
            "nb_en_cours": t["nb_en_cours"] or 0,
            "montant_signe": float(t["montant_signe"] or 0),
            "montant_en_cours": float(t["montant_en_cours"] or 0),
            # Deux définitions : sur tous les devis, ou seulement sur ceux qui ont une réponse.
            "taux_signature_tous": _pourcentage(t["nb_signes"] or 0, t["nb_devis"]),
            "taux_signature_reponses": _pourcentage(
                t["nb_signes"] or 0, (t["nb_signes"] or 0) + (t["nb_perdus"] or 0)
            ),
            "par_statut": _lignes(c, PAR_STATUT),
            "signe_par_mois": _lignes(c, SIGNE_PAR_MOIS),
        }


def alertes(moteur, aujourd_hui=None):
    limite = (aujourd_hui or date.today()) - timedelta(days=JOURS_SANS_REPONSE)
    with moteur.connect() as c:
        return {
            "devis_sans_reponse": _lignes(c, SANS_REPONSE, limite=limite),
            "tva_reduite_sans_rge": _lignes(c, TVA_SANS_RGE),
            "heures_depassees": _lignes(c, HEURES_DEPASSEES),
        }
