# Graphe de connaissances (Neo4j)

Le référentiel de Bruno (`data/2-Referentiels-Ateliers-Michel.xlsx` : 14 produits, 9 règles RGE/TVA, 5 accords fournisseurs) est chargé dans Neo4j. Le graphe répond à trois questions, chaque réponse citant l'identifiant de sa source (ref produit, code règle, id accord) :

1. Quelles règles RGE/TVA s'appliquent à ce produit, et le seuil thermique est-il respecté ?
2. Quel est le prix de ce produit, chez quel fournisseur, avec quelle remise ?
3. Quels accords fournisseurs expirent bientôt (alertes du brief du matin) ?

## Ontologie

```mermaid
graph LR
  P[Produit<br/>ref] -- FOURNI_PAR --> F[Fournisseur<br/>nom]
  A[Accord<br/>id] -- AVEC --> F
  P -- DANS_CATEGORIE --> C[Categorie<br/>nom]
  P -- EST_UN --> T[TypeOuvrage<br/>code]
  R[Regle<br/>code] -- CONCERNE --> T
  F2[Fournisseur des factures] -. "ALIAS_DE (si confirmé)" .-> F
```

| Noeud | Clé unique | Vient de |
|---|---|---|
| `Produit` | `ref` | onglet Grille_Tarifs_Fournisseurs |
| `Fournisseur` | `nom` | catalogue, accords, et factures scannées (`dans_referentiel: false`) |
| `Regle` | `code` | onglet Regles_RGE_2026, avec `type` (eligibilite_rge, tva, majoration) et le seuil découpé (`seuil_operateur`, `seuil_valeur`, `grandeur` : uw, ud ou delta_r) |
| `Accord` | `id` (ex. `ACCORD-K-LINE`) | onglet Accords_Fournisseurs, `date_fin` en type date Neo4j |
| `Categorie` | `nom` | colonne Categorie du catalogue |
| `TypeOuvrage` | `code` (fenetre, volet_roulant...) | déduit de la désignation par `agent.referentiel.analyser_designation` |

`TypeOuvrage` est le pivot : une règle ne vise pas un produit précis mais un type d'ouvrage (RGE-VOLET-04 concerne tous les volets). La table type → règle vient de `agent/regles.py`, pour que le graphe et le pré-devis ne se contredisent pas.

Contrat avec le module agent : `agent/referentiel.py` (`Neo4jReferentiel`) lit les labels `Produit`, `Fournisseur`, `Regle`, `Accord`, les relations `FOURNI_PAR` et `AVEC` et les noms de propriétés tels quels. Un test vérifie que l'agent lit dans le graphe exactement le même référentiel que dans l'Excel.

## Fichiers

| Fichier | Rôle |
|---|---|
| `ontologie.py` | labels, relations, contraintes d'unicité, règle → types d'ouvrage |
| `extraction.py` | Excel → listes de noeuds et relations (pur Python, testable sans base) |
| `chargement.py` | écrit dans Neo4j, idempotent ; commande `python -m graphe.chargement` |
| `requetes.py` | les requêtes Cypher et les fonctions appelées par l'API et l'agent |
| `routes.py` | routes FastAPI `/graphe/...` |
| `connexion.py` | connexion à Neo4j à partir des variables d'environnement |
| `fournisseurs_factures.json` | fournisseurs vus sur les factures, et leurs alias confirmés |

## Utilisation

Dans `.env` (jamais commité) : `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, et `NEO4J_DATABASE` si la base n'est pas celle par défaut.

```
.venv\Scripts\python -m graphe.chargement
```

Affiche par exemple : `Graphe chargé : 14 produits, 9 fournisseurs, 9 regles, 5 accords, 7 categories, 10 types_ouvrage, 56 relations`. On peut le relancer : le résultat est le même. Ce qui a disparu de l'Excel est supprimé du graphe (sauf avec `--sans-purge`).

Pour que l'agent lise le graphe au lieu de l'Excel : `REFERENTIEL_SOURCE=neo4j` dans `.env`.

Dans l'API (Kacem) :

```python
from graphe.routes import router as graphe_router
app.include_router(graphe_router)
```

| Route | Réponse |
|---|---|
| `GET /graphe/sante` | nombre de noeuds et de relations |
| `GET /graphe/produits/{ref}/regles` | règles du produit, seuil respecté ou non, TVA proposée et sources |
| `GET /graphe/produits/{ref}/prix?aujourd_hui=2026-12-17` | prix catalogue, fournisseur, accord et remise applicable |
| `GET /graphe/regles/{code}` et `/graphe/regles/majorations` | détail d'une règle, majorations de pose |
| `GET /graphe/alertes/accords?preavis_jours=30` | accords expirés, inactifs ou qui expirent bientôt |
| `GET /graphe/fournisseurs` et `/graphe/fournisseurs/resoudre?nom=KPRO` | fournisseurs, et recherche d'un nom lu sur une facture |

Exemples de résultats (17/12/2026) :

- `VR-SOLAIRE-BUB-08` : Delta R 0,22 ne respecte pas `> 0,22` (RGE-VOLET-04), donc TVA 10 % (TVA-RENO-STD-05).
- `KL-BAIE-ALU-02` : achat 980 € HT, remise K-Line 8 % donc 901,60 €, accord qui expire le 31/12/2026.
- Alertes : Millet expiré depuis le 30/06/2026 ; K-Line, Deceuninck, Bubendorff, Somfy / Bubendorff expirent le 31/12/2026, dans 14 jours.

## Tests

```
.venv\Scripts\python -m pytest tests/test_graphe.py
```

Sans base, seuls les tests d'extraction tournent. Les tests d'intégration **effacent la base** : ils ne s'exécutent que si `NEO4J_TEST_URI` est défini, jamais sur `NEO4J_URI`. Avec Docker :

```
docker run -d -p 7687:7687 -e NEO4J_AUTH=neo4j/motdepasse-test neo4j:5
NEO4J_TEST_URI=bolt://localhost:7687 NEO4J_TEST_PASSWORD=motdepasse-test pytest tests/test_graphe.py
```

## Limites

- **Fournisseurs des factures ≠ référentiel.** Les factures viennent de KPRO Menuiseries, MENUIZ'OUEST et FENÊTRALU SAS, absents du référentiel (K-Line, Deceuninck...). Ils sont dans le graphe avec `dans_referentiel: false` et sans équivalence : rien ne prouve que KPRO = K-Line. Question posée au prof ; si l'équivalence est confirmée, remplir `alias_de` dans `fournisseurs_factures.json` et recharger.
- **Accords de démo.** L'onglet Accords_Fournisseurs indique lui-même « DONNÉES DE DÉMO ». Quatre accords expirent le 31/12/2026.
- **TVA sous conditions.** Le graphe dit si le produit respecte le seuil RGE. Le taux final dépend aussi de l'âge du logement (plus de 2 ans) et de l'usage (habitation) : c'est `agent/regles.determiner_tva` qui tranche, avec les infos du chantier. Le graphe donne le même résultat que lui quand ces deux conditions sont remplies (testé sur les 14 produits).
- **Les majorations** (dépose totale, étage, hyper-centre) dépendent du chantier, pas du produit : elles ne sont reliées à rien, on les lit par leur type.
- **Une seule valeur thermique par produit** (`coef_thermique`) : Uw, Ud ou Delta R selon le type. Le Sw (facteur solaire, demandé par RGE-FEN-01) n'est pas dans le catalogue et n'est donc pas vérifié.
- **Pas d'historique** : le graphe est une photo du fichier Excel au moment du chargement.
- Testé sur Neo4j 5 en local (Docker). Pas encore lancé sur l'instance Aura de l'équipe.
- Les prix restent des propositions : Bruno les valide.
