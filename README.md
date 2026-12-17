# Copilote Ateliers Michel

Application web qui aide Bruno, menuisier, à préparer ses devis. Projet de groupe, hackathon MD5 HETIC. Rendu : vendredi 18 décembre 2026.

## Installation

Il faut Git, **Python 3.13** et **Node.js 20 ou plus récent**.

```
git clone -b dev https://github.com/soukainagoumih/copilote-ateliers-michel.git
cd copilote-ateliers-michel
```

### Windows (PowerShell)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
cd frontend
npm ci
```

### Mac / Linux

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
cd frontend
npm ci
```

Remplissez ensuite `.env` avec vos clés. Ce fichier ne doit jamais aller sur GitHub.

## Créer la base de données

Sans adresse Neon, laissez `DATABASE_URL=` vide dans `.env` : une base locale est créée. Cette commande efface et recharge les tables :

```
.venv\Scripts\python -m backend.base
```

## Vérifier l'installation

À la racine du projet (sur Mac et Linux, remplacez `.venv\Scripts\python` par `.venv/bin/python`) :

```
.venv\Scripts\python -c "import pandas, fastapi, neo4j, google.genai; print('OK')"
```

Pour le front, lancez ces commandes puis ouvrez http://localhost:5173 :

```
cd frontend
npm run dev
```

## Organisation

| Dossier | Contenu | Responsable |
|---|---|---|
| `backend/` | Nettoyage des données et SQL | Soukaina |
| `backend/api/` | Structure de l'API FastAPI et déploiement | Kacem |
| `graphe/` | Produits, fournisseurs, règles RGE/TVA, accords | Hocine |
| `agent/` | Pré-devis et questions au référentiel (LLM) | Samy |
| `frontend/` | Interface | Maha |
| `data/` | Fichiers fictifs de Bruno, à ne pas modifier | Tous |
| `tests/` | Tests | Tous |

Kacem prépare la structure de l'API, puis chacun écrit les routes de son module.

## Travailler à plusieurs

- `dev` : la branche commune, qui regroupe le travail de tout le monde.
- `main` : la version finale. On y fusionne `dev` une seule fois, à la fin.

On ne travaille directement ni sur `main`, ni sur `dev`. Chacun crée sa branche depuis `dev` :

```
git switch dev
git pull
git switch -c nom-de-ma-branche
```

Puis, une fois le travail prêt :

```
git add fichiers-modifies
git commit -m "feat: ce que j'ai fait"
git push -u origin nom-de-ma-branche
```

Ouvrez ensuite une pull request **vers `dev`** (GitHub propose `main` par défaut, il faut le changer) et faites-la relire par un autre membre.

Pour récupérer dans votre branche le travail ajouté à `dev` par les autres :

```
git fetch
git merge origin/dev
```

### Étiquettes des commits

Chaque message de commit commence par une étiquette :

| Étiquette | Quand l'utiliser | Exemple |
|---|---|---|
| `feat:` | Nouvelle fonctionnalité | `feat: ajout de la route /alertes` |
| `fix:` | Correction d'un bug | `fix: correction du calcul de la TVA` |
| `docs:` | Documentation | `docs: mise à jour du README` |
| `test:` | Tests | `test: vérification des doublons` |
| `refactor:` | Code réorganisé, même résultat | `refactor: découpage du nettoyage` |
| `chore:` | Configuration, dépendances | `chore: ajout d'une bibliothèque` |

### Dépendances

Si vous ajoutez une bibliothèque Python, ajoutez-la aussi dans `requirements.txt` avec sa version.

## Manifestos d'usage de l'IA

- [Manifesto de Soukaina](MANIFESTO-soukaina.md)
