# Module `agent/` : LLM et agent

Trois fonctions pour Bruno, exposées en routes FastAPI :

| Fonction | Route | Ce que fait le LLM | Ce que fait le code |
|---|---|---|---|
| Notes → pré-devis | `POST /agent/pre-devis` | Lit les notes et remplit une fiche structurée (ouvrages, étage, année, budget...). **Aucun prix.** | Choisit les références, la TVA, les majorations, calcule les prix, liste les alertes |
| Validation de Bruno | `POST /agent/pre-devis/{id}/valider` | rien | Applique les corrections de Bruno, refuse s'il reste une ligne sans prix, passe le statut à `valide` |
| Question au référentiel | `POST /agent/questions` | Choisit et appelle des outils (recherche produit, TVA, accords, règles), rédige la réponse | Les outils lisent le référentiel ; les **sources renvoyées sont celles réellement lues**, pas celles que le modèle prétend citer |
| Lecture de facture | `POST /agent/factures` (image) | Lit le scan (Gemini vision) et recopie les champs, sans calculer | Vérifie les totaux, rapproche chaque ligne du catalogue, compare au prix d'achat, signale avoirs, paiements incohérents, fournisseurs hors accord |

Routes de démo : `GET /agent/notes-exemples`, `GET /agent/factures/exemples`, `POST /agent/factures/exemples/{nom}`, `GET /agent/pre-devis`, `GET /agent/referentiel/etat`.

## Principe : le LLM lit, le code décide

Aucun prix, aucun taux de TVA ne vient du LLM. Ils sortent de `regles.py`, qui lit les seuils et pourcentages dans le référentiel (si Bruno change le seuil RGE-FEN-01, la décision suit, voir `test_seuil_lu_dans_le_referentiel`). Le LLM sert uniquement à transformer du texte ou une image en données structurées, et à choisir quels outils appeler pour répondre à une question.

```
notes ──Gemini──> FicheChantier ──regles.py──> pré-devis (brouillon) ──Bruno valide──> statut "valide"
question ──Gemini + outils──> réponse + sources lues par les outils
scan JPG ──Gemini vision──> FactureExtraite ──contrôles──> lignes rapprochées + alertes
```

## Fichiers

| Fichier | Rôle |
|---|---|
| `referentiel.py` | Charge produits, règles, accords depuis l'Excel (défaut) ou Neo4j (`REFERENTIEL_SOURCE=neo4j`) |
| `regles.py` | Choix du produit, TVA (RGE-FEN-01 → TVA-NEUF-AGENC-06), majorations (MAJ-07/08/09), chiffrage |
| `schemas.py` | Schémas Pydantic imposés à Gemini (`response_schema`) et corps des requêtes |
| `llm.py` | Client Gemini derrière une interface ; remplaçable par un faux en test |
| `pre_devis.py`, `questions.py`, `factures.py` | Les trois fonctions |
| `routes.py` | Le `APIRouter` à inclure dans l'API principale |
| `app_dev.py` | Mini-application pour tester le module seul |
| `eval/` | Vérité terrain (4 fiches, 6 factures, 10 questions) et script d'évaluation avec le vrai Gemini |

## Lancer

```bash
# .env : GEMINI_API_KEY=... (et GEMINI_MODEL si besoin)
.venv/bin/python -m pytest tests -q                      # 42 tests, sans appel à Gemini
.venv/bin/python -m uvicorn agent.app_dev:app --reload   # puis http://localhost:8000/docs
.venv/bin/python -m agent.eval.lancer_eval               # évaluation réelle -> agent/eval/resultats.md
```

Le référentiel est lu dans `data/2-Referentiels-Ateliers-Michel.xlsx` (copié depuis le pack) ou à l'emplacement donné par `REFERENTIEL_PATH`.

## Brancher dans l'API (Kacem)

```python
from agent.routes import router as agent_router
app.include_router(agent_router)
```

Sans clé Gemini, les routes LLM renvoient une 503 lisible (`GEMINI_API_KEY manquante`) au lieu de planter.

## Brancher le graphe (Hocine)

Mettre `REFERENTIEL_SOURCE=neo4j`. Les trois requêtes Cypher sont en haut de `Neo4jReferentiel` dans `referentiel.py` : il suffit d'aligner les labels et propriétés sur l'ontologie du graphe. Le reste du module ne change pas, et les sources affichent alors « graphe Neo4j ».

## Pour l'interface (Maha)

Pré-devis renvoyé par `POST /agent/pre-devis` :

```jsonc
{
  "id": "3f2a...", "statut": "brouillon",
  "fiche": { "client": "Gaudin", "annee_construction": 1978, "ouvrages": [...] },
  "lignes": [{
    "index": 0, "designation": "Baie coulissante alu 240 cm RAL 7016 anthracite",
    "citation": "salon : baie 240 alu RAL 7016 ...",       // passage des notes, à afficher
    "ref_produit": "KL-BAIE-ALU-02", "quantite": 1,
    "prix_fourniture_unitaire_ht": 1470.0, "cout_pose_unitaire_ht": 346.5, "total_ligne_ht": 1816.5,
    "taux_tva": 5.5, "code_regle_tva": "RGE-BAIE-02", "justification_tva": "Uw 1.4 <= 1.4 ...",
    "certitude_tva": "certaine",                            // ou "hypothese" : à surligner
    "a_completer": false,                                   // true : hors catalogue, prix à saisir
    "remarques": ["cotes relevées 240 cm vs standard ..."],
    "interne": { "remise_fournisseur_pct": 8, "marge_fourniture_unitaire_ht": 568.4 }  // jamais côté client
  }],
  "totaux": { "total_ht": 4889.0, "tva": [{"taux": 5.5, "base_ht": 4889.0, "montant": 268.9}],
              "total_ttc": 5157.9, "complet": true },
  "alertes": [{ "niveau": "bloquant|attention|info", "message": "..." }],
  "questions": ["Cotes exactes de la fenêtre de cuisine ?"],
  "mentions_devis": ["Fourniture et pose de fenêtres certifiées RGE ..."],
  "sources": [{ "type": "regle", "id": "RGE-BAIE-02", "reference": "Arrêté du 17 novembre 2020 ...", "origine": "..." }]
}
```

Validation : `POST /agent/pre-devis/{id}/valider` avec
`{"valide_par": "Bruno", "corrections": [{"index": 1, "quantite": 4, "prix_fourniture_unitaire_ht": 390}]}`.
Pour une ligne hors catalogue, le prix saisi est pose comprise. Réponse 422 s'il reste une ligne sans prix.

## Choix métier à faire valider par Bruno

- **Majorations additives** : dépose (+25 %) et étage sans ascenseur (+15 %) donnent +40 % de temps de pose.
- **Dépose** appliquée dès que les notes parlent de remplacement ou de dépose, signalée « à retirer si pose en rénovation » (la règle MAJ-07 vise un dormant scellé).
- **Âge du logement inconnu** : supposé > 2 ans, TVA marquée `hypothese` et alerte affichée.
- **Remise fournisseur** : elle baisse le coût d'achat (la marge de Bruno), pas le prix client, qui reste le prix de vente catalogue.
- **Cotes hors standard** (> 10 % d'écart) : le prix catalogue est conservé et signalé « à ajuster ». Pas de règle de prix au m² dans le référentiel, donc pas d'extrapolation.
- **Volet solaire Bubendorff** : Delta R = 0,22, la règle exige > 0,22. Il n'est donc pas éligible au 5,5 %.
- Le slide de kick-off cite « baie alu des Gaudin → RGE-FEN-01 ». D'après le référentiel, une baie coulissante relève de **RGE-BAIE-02** (Uw 1,40 ≤ 1,40). Même taux (5,5 %), règle différente.

## Limites connues

- L'évaluation avec le vrai Gemini reste à lancer (`lancer_eval`) : les 42 tests valident la logique avec un faux LLM, pas la qualité de lecture du modèle. Les scores réels sont à reporter ici.
- Les pré-devis sont stockés en fichiers JSON (`var/pre_devis/`), perdus à chaque redéploiement sur un hébergement gratuit. À remplacer par une table SQL.
- Le catalogue n'a ni volets battants ni fenêtres cintrées : ces lignes sortent « à compléter ».
- Les factures viennent de KPRO, Menuiz'Ouest et Fenêtralu, absents du référentiel. Les écarts de prix sont donc mesurés par rapport au tarif catalogue d'un produit équivalent, et non à un tarif négocié.
- Le rapprochement des lignes de facture repose sur des mots-clés (type, matériau, vantaux) : une désignation exotique peut ne pas être reconnue.
