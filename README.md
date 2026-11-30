# Vigie Wouri Marketplace

**Groupe G12** · TP de groupe « Scraping de données, images et captures d'écran » · KEYCE, Master 1 · 2026-2027

La Vigie collecte chaque jour les annonces de Wouri Marketplace et leurs images, capture les pages telles que
l'acheteur les voit, lit le prix affiché, le compare au prix saisi et produit un rapport pour la modération et la DSI.

---

## 1. Avancement

| Mission | Contenu | État |
|---|---|---|
| 1 | Module commun de collecte responsable | Terminée |
| 2 | Collecte des annonces avec Scrapy | Terminée |
| 3 | Rendu dynamique, captures d'écran, API partenaire | À faire |
| 4 | Téléchargement asynchrone des images, Commons | À faire |
| 5 | Lecture des captures (OCR), annonces suspectes | À faire |
| 6 | Mise en production, rapport | À faire |

---

## 2. Installation

Les commandes sont écrites pour **PowerShell**. Lance-les **une par une**, depuis la racine du dépôt.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

---

## 3. Configuration

Le fichier `.env` n'est **jamais** commité. Il se remplit avec les valeurs du groupe.

| Variable | Obligatoire | Exemple | Rôle |
|---|---|---|---|
| `VIGIE_GROUPE` | Oui | `G12` | Code du groupe, utilisé dans le User-Agent |
| `VIGIE_COURRIEL` | Oui | adresse réelle de contact | User-Agent Wouri et Wikimedia (adresse réelle exigée) |
| `VIGIE_BASE_WOURI` | Non | `http://127.0.0.1:8000` | Adresse du site |
| `VIGIE_DELAI_WOURI` | Non | `1.2` | Délai entre deux requêtes, en secondes |
| `VIGIE_BASE_DONNEES` | Non | `data/vigie.sqlite` | Base SQLite |
| `VIGIE_MOT_DE_PASSE_PARTENAIRE` | Mission 3 | voir le LISEZMOI du site | Compte de l'espace partenaire |

Le module refuse les valeurs d'exemple et les adresses mal formées, avec un message qui indique la valeur lue.

---

## 4. Utilisation

| Besoin | Commande |
|---|---|
| Lancer le site (dossier `wouri_marketplace`) | `python serveur.py` |
| Lancer les tests (sans le site) | `.\.venv\Scripts\python.exe -m pytest -q tests` |
| Voir le module commun en action | `.\.venv\Scripts\python.exe demo.py` |
| Collecter les annonces (site lancé, Mission 2) | `.\.venv\Scripts\python.exe -m vigie.annonces` |

---

## 5. Structure du dépôt

| Chemin | Contenu |
|---|---|
| `vigie/commun/` | Mission 1 : configuration, politesse, journal des requêtes, clients HTTP |
| `vigie/annonces/` | Mission 2 : projet Scrapy (araignée, middleware, pipelines), modèles Pydantic, base SQLite |
| `scrapy.cfg` | Désigne les réglages Scrapy (`vigie/annonces/reglages.py`) |
| `tests/` | Tests automatisés, sans réseau ni site |
| `tests/fixtures/` | Pages du site enregistrées, utilisées par les tests |
| `TACHES.md` | Répartition des tâches entre les membres |
| `JOURNAL.md` | Journal de bord daté |
| `.env.example` | Modèle de configuration, sans valeurs réelles |

---

## 6. Règles de collecte

| Règle | Application |
|---|---|
| Identification | `VigieWouri/1.0 (+G12; courriel)` vers Wouri, User-Agent conforme à la politique Wikimedia vers Commons |
| robots.txt | Lu avant la première requête vers Wouri ; une adresse interdite n'est jamais envoyée |
| Rythme | Crawl-delay respecté, au moins 1,2 s entre deux requêtes vers Wouri |
| Erreurs 429 et 503 | En-tête `Retry-After` respecté ; sans lui, au moins 5 s, doublées à chaque essai |
| Concurrence | 2 requêtes simultanées au plus vers Wouri, 3 au plus vers Commons |
| Traçabilité | Chaque requête est enregistrée dans la table `requetes` |
| Secrets | `.env` et `groupe.env` ne sont jamais versionnés |

---

## 7. Équipe

| Membre | Rôle |
|---|---|
| Chef de groupe | Coordination, Mission 1, volet cybersécurité |
| Mokala Ryan | Voir `TACHES.md` |
| Elie Majeme | Voir `TACHES.md` |
| Bogni Alexandre | Voir `TACHES.md` |

---

## 8. Mission 2 : collecte des annonces

### Ce que fait la collecte

La commande `python -m vigie.annonces` (ou `scrapy crawl wouri`) parcourt la liste paginée par le lien `rel="next"`,
ouvre chaque fiche, puis chaque page partenaire. Elle passe par le middleware `PolitesseMiddleware`, qui applique la
même politique que le reste de la Vigie : robots.txt, rythme, `Retry-After`, journal `requetes`.

| Étape | Rôle | Fichier |
|---|---|---|
| Araignée | Suit les liens et produit des items bruts | `vigie/annonces/araignees/wouri.py` |
| Analyse | Extrait les champs du HTML (fonctions pures) | `vigie/annonces/analyse.py` |
| Validation | Un modèle Pydantic accepte ou rejette chaque item | `vigie/annonces/modeles.py`, `pipelines.py` |
| Enregistrement | Upsert SQLite : relancer ne crée pas de doublon | `vigie/annonces/base.py`, `pipelines.py` |
| Politique de collecte | robots.txt, rythme, 429/503 pour Scrapy | `vigie/annonces/middleware.py` |

### Tables de la base

| Table | Clé | Contenu |
|---|---|---|
| `annonces` | `id` | Fiche validée, `premiere_collecte` et `date_collecte`, `bandeau`, `nb_photos_galerie`, `incoherences` |
| `photos` | `(annonce, url)` | Toutes les tailles proposées (400, 800 et 1200 px) ; `origine` = liste, fiche, json-ld, puis galerie (Mission 3) |
| `partenaires` | `id` | Page partenaire |
| `photos_partenaires` | `(partenaire, url)` | Photos de ville avec leur légende « origine inconnue » (remplacées en Mission 4) |
| `controles` | `(chemin, jour, source)` | Jeton du `<meta wouri-controle>`, source `meta-html` |
| `rejets` | `(url, jour)` | Annonces invalides et pages en erreur, avec le motif |
| `requetes` | | Journal de la Mission 1 |

### Ce qui est rejeté

| Règle | Exemple de rejet |
|---|---|
| Prix entier strictement positif | `prix: Input should be greater than 0` |
| ISBN-13 avec clé de contrôle correcte | `isbn: ISBN-13 invalide` |
| État parmi `neuf`, `bon état`, `usé` | `etat: Input should be 'neuf', 'bon état' or 'usé'` |
| Au moins une photo, date valide, identifiant `A0001` | |
| Jeton de contrôle : 16 caractères hexadécimaux | |
| Page en erreur HTTP (404, 5xx après réessais) | `HTTP 404` |

Un écart entre le prix de la liste, du JSON-LD et du texte de la fiche n'est pas un rejet : il est noté dans
`annonces.incoherences`, sans correction.

### Ce que la Mission 2 ne fait pas, volontairement

| Sujet | Où il est traité |
|---|---|
| Photos supplémentaires chargées par JavaScript (`galerie-suite`, `data-nb`) | Mission 3 (Playwright) |
| Prix du bandeau promotionnel (canvas) et jeton du canvas `controle-visuel` | Missions 3 et 5 (capture d'écran et OCR). Le HTML n'en est pas décodé |
| Téléchargement des images | Mission 4 |
