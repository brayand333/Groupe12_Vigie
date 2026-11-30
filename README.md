# Vigie Wouri Marketplace

**Groupe G12** · TP de groupe « Scraping de données, images et captures d'écran » · KEYCE, Master 1 · 2026-2027

La Vigie collecte chaque jour les annonces de Wouri Marketplace et leurs images, capture les pages telles que
l'acheteur les voit, lit le prix affiché, le compare au prix saisi et produit un rapport pour la modération et la DSI.

---

## 1. Avancement

| Mission | Contenu | État |
|---|---|---|
| 1 | Module commun de collecte responsable | Terminée, 21 tests |
| 2 | Collecte des annonces avec Scrapy | À faire |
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

---

## 5. Structure du dépôt

| Chemin | Contenu |
|---|---|
| `vigie/commun/` | Mission 1 : configuration, politesse, journal des requêtes, clients HTTP |
| `tests/` | Tests automatisés, sans réseau |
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
