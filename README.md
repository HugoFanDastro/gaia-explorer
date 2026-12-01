# GAIA Explorer

GAIA Explorer est une application interactive d'exploration
tridimensionnelle du voisinage stellaire à partir des
catalogues de la mission Gaia.

## État du projet

- Version en développement : V1 PC
- Catalogue actuellement utilisé : Gaia DR3
- Époque de référence : J2016.0
- Rayon du catalogue principal : 100 parsecs
- Nombre de sources : 372 226
- Critère de sélection : parallax_over_error >= 10
- Adaptation à Gaia DR4 prévue

## Fonctionnalités

- Acquisition adaptative des données Gaia par régions HEALPix
- Cache local et reprise des téléchargements
- Exploration tridimensionnelle interactive
- Navigation orbitale et vol libre
- Recherche par identifiant Gaia et nom astronomique
- Résolution des noms via SIMBAD
- Mesures de distances interstellaires
- Estimation des durées de voyage
- Diagramme de Hertzsprung-Russell interactif
- Filtres scientifiques et photométriques
- Exploration temporelle sur +/- 100 000 ans
- Trajectoires stellaires
- Classements des vitesses spatiales
- Recherche des rapprochements stellaires

## Architecture

| Répertoire | Responsabilité |
|---|---|
| config/ | Configuration générale |
| src/catalogs/ | Acquisition des catalogues |
| src/storage/ | Cache et persistance |
| src/science/ | Calculs scientifiques |
| src/api/ | API FastAPI |
| src/visualization/ | Visualisation Plotly historique |
| web/ | Interface Three.js |
| tests/ | Tests automatisés Python |
| web/tests/ | Tests automatisés JavaScript |

## Environnement de référence

- Windows
- Python 3.14.7
- pip 26.3
- Node.js 26.13.0
- npm 11.20.0
- Three.js 0.187.0

Les dépendances Python directes sont définies dans
requirements.txt.

L'instantané de l'environnement Python est conservé
dans requirements-lock.txt.

Les dépendances JavaScript sont définies dans
web/package.json et web/package-lock.json.

## Installation

Depuis la racine du projet, dans PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

Push-Location web
npm ci
Pop-Location
```

La reconstruction complète de l'environnement verrouillé
reste à valider dans un environnement isolé.

## Stockage des données

Les données sont stockées hors du répertoire du projet :

    C:\GAIA_Data

Ce répertoire contient notamment les catalogues bruts,
les caches, les journaux et les résultats d'audit.

La configuration du stockage est définie dans
config/settings.py.

## Acquisition du catalogue

```powershell
python main.py --full-sky --radius 100 --no-map
```

Cette commande peut effectuer des requêtes distantes.

## Vérification hors ligne

```powershell
python main.py --full-sky --offline --no-map
```

Cette commande charge le catalogue local sans acquisition
réseau.

## Démarrage manuel

```powershell
python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
```

Interface locale :

    http://127.0.0.1:8000/explorer/

Ne pas démarrer une seconde instance si le serveur est
déjà actif.

## Démarrage automatisé

L'automatisation du démarrage et l'accès distant privé
relèvent de l'installation locale du propriétaire. Ils ne
font pas partie de ce dépôt et ne sont pas nécessaires à
l'utilisation de l'application.

## Tests automatisés

Python :

```powershell
python -m pytest -q
```

JavaScript :

```powershell
Push-Location web
npm test
Pop-Location
```

Dernière référence validée au 1er décembre 2026 :

- 410 tests Python réussis
- 256 tests JavaScript réussis
- 372 226 sources chargées hors ligne

## Principes scientifiques

- Conservation des mesures originales.
- Coordonnées cartésiennes dans le repère ICRS.
- Distances estimées par inversion de la parallaxe.
- Calculs scientifiques principaux en float64.
- Représentation graphique en float32.
- Propagation temporelle rectiligne uniforme.
- Distinction entre cinématique complète et partielle.
- Absence de vitesse radiale non assimilée à une
  mesure réelle.

## Limites scientifiques actuelles

- La qualité observationnelle individuelle de toutes
  les sources n'est pas certifiée.
- Les distances issues des parallaxes sont des estimations.
- Les accélérations gravitationnelles ne sont pas modélisées.
- Les couleurs stellaires sont illustratives.
- Les incertitudes et covariances ne sont pas encore
  propagées dans toutes les fonctionnalités.
- Certaines mesures interactives utilisent les données
  graphiques float32.
- Les classements de rapprochements constituent des
  listes de candidats et non des prédictions certifiées.

## Sauvegardes

Les sauvegardes hors ligne comprennent le projet et
les données locales.

Elles sont conservées sur un support externe chiffré
et contrôlées par empreintes SHA-256.

La restauration complète reste à valider.

## Feuille de route

1. Audit scientifique DR3 - clôturé avec réserves.
2. Audit technique - en cours.
3. Corrections scientifiques et techniques.
4. Adaptation à Gaia DR4.
5. Refonte graphique et direction artistique.
6. Documentation et validation finale.

## Sources astronomiques

- Gaia : https://www.cosmos.esa.int/web/gaia
- SIMBAD : https://simbad.cds.unistra.fr/
- Gaia TAP Heidelberg : https://gaia.ari.uni-heidelberg.de/tap

## Licence

Licence du projet non définie à ce stade.