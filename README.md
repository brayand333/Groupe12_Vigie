# Vigie Wouri Marketplace

**Groupe G12** · TP de groupe « Scraping de données, images et captures d'écran » · KEYCE, Master 1 · 2026-2027

La Vigie collecte les annonces de Wouri Marketplace et leurs images, capture les pages telles que l'acheteur les voit, lit les informations des espaces partenaires et conserve les données dans une base SQLite. Elle prépare les éléments nécessaires à la modération et à la DSI.

---

## 1. Avancement

| Mission | Contenu | État |
|---|---|---|
| 1 | Module commun de collecte responsable | Terminée |
| 2 | Collecte des annonces avec Scrapy | Terminée |
| 3 | Rendu dynamique, captures d'écran et API partenaire | Terminée |
| 4 | Téléchargement asynchrone des images Wouri et Wikimedia Commons | Terminée |
| 5 | Lecture des captures (OCR), annonces suspectes | Code et tests faits, `reference.csv` à relever |
| 6 | Mise en production et rapport | En cours : Bogni Alexandre (ALEX-MBOGNING) |

---

## 2. Installation

Les commandes sont écrites pour **PowerShell**. Lance-les une par une depuis la racine du dépôt.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Pour utiliser Playwright, installer également le navigateur Chromium si nécessaire :

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

---

## 3. Configuration

Le fichier `.env` n'est **jamais** commité. Il se remplit avec les valeurs du groupe.

| Variable | Obligatoire | Exemple | Rôle |
|---|---|---|---|
| `VIGIE_GROUPE` | Oui | `G12` | Code du groupe, utilisé dans le User-Agent |
| `VIGIE_COURRIEL` | Oui | Adresse réelle de contact | User-Agent Wouri et Wikimedia |
| `VIGIE_BASE_WOURI` | Non | `http://127.0.0.1:8000` | Adresse du site |
| `VIGIE_DELAI_WOURI` | Non | `1.2` | Délai entre deux requêtes |
| `VIGIE_BASE_DONNEES` | Non | `data/vigie.sqlite` | Base SQLite |
| `VIGIE_MOT_DE_PASSE_PARTENAIRE` | Mission 3 | Voir le LISEZMOI du site | Accès à l'espace partenaire |

Le module refuse les valeurs d'exemple et les adresses mal formées.

Ne jamais partager le véritable fichier `.env`.

---

## 4. Utilisation

Les commandes suivantes sont à exécuter depuis la racine du dépôt.

| Besoin | Commande |
|---|---|
| Lancer le site Wouri (dossier `wouri_marketplace`, fichier `groupe.env` avec `WOURI_GROUPE=G12`) | `python serveur.py` |
| Lancer les tests automatisés (sans le site) | `.\.venv\Scripts\python.exe -m pytest -q tests` |
| Voir le module commun en action | `.\.venv\Scripts\python.exe demo.py` |
| Mission 2 seule : collecter les annonces | `.\.venv\Scripts\python.exe -m vigie.annonces` |
| Mission 3 seule : captures et API partenaire | `.\.venv\Scripts\python.exe -m vigie.navigateur` |
| Mission 4 seule : photos (et `--commons`) | `.\.venv\Scripts\python.exe -m vigie.images` |
| Mission 5 seule : lecture des captures | `.\.venv\Scripts\python.exe -m vigie.lecture` |
| Tester le téléchargement d'une image Wouri | `python tester_telechargement.py` |
| Télécharger les images Wikimedia Commons | `python telecharger_commons.py` |
| Vérifier les images Commons dans SQLite | `python verifier_commons.py` |

Ordre d'exécution sur une base vide : `vigie.annonces`, puis `vigie.navigateur`, `vigie.images`, `vigie.lecture`.
Essai complet du 30/11 sur le site G12 (base vide) : 160 annonces, 160 captures, 619 photos (26 avec position GPS),
9 écarts de prix, 16 annonces aux photos presque identiques, jetons de contrôle relevés : 184 HTML, 619 images,
160 rendus (canvas), aucune réponse 429.

Pour les commandes nécessitant le site Wouri, celui-ci doit être démarré dans un autre terminal.

---

## 5. Structure du dépôt

| Chemin | Contenu |
|---|---|
| `vigie/commun/` | Mission 1 : configuration, politesse, journal des requêtes et clients HTTP |
| `vigie/annonces/` | Mission 2 : projet Scrapy, analyse, validation et base SQLite |
| `vigie/images/` | Mission 4 : téléchargement et collecte des images Wouri et Commons |
| `vigie/navigateur/` | Mission 3 : automatisation du navigateur et captures |
| `tests/` | Tests automatisés |
| `tests/fixtures/` | Pages enregistrées utilisées par les tests |
| `data/images/` | Images téléchargées depuis Wouri |
| `data/images/commons/` | Images téléchargées depuis Wikimedia Commons |
| `data/commons/` | Attributions des images Commons |
| `telecharger_commons.py` | Lanceur du téléchargement Wikimedia Commons |
| `tester_telechargement.py` | Test du téléchargement d'une image Wouri |
| `verifier_commons.py` | Vérification des enregistrements Commons dans SQLite |
| `scrapy.cfg` | Configuration du projet Scrapy |
| `TACHES.md` | Répartition des tâches entre les membres |
| `JOURNAL.md` | Journal de bord |
| `.env.example` | Modèle de configuration sans valeurs secrètes |

---

## 6. Règles de collecte

| Règle | Application |
|---|---|
| Identification | User-Agent spécifique au groupe G12 |
| robots.txt | Respect des règles applicables à Wouri |
| Rythme | Délai minimal configuré entre les requêtes Wouri |
| Erreurs 429 et 503 | Respect de `Retry-After` et temporisation en cas de refus |
| Concurrence Wouri | 2 requêtes simultanées au plus |
| Concurrence Commons | 3 téléchargements simultanés au plus |
| Traçabilité | Requêtes enregistrées dans SQLite |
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

### Fonctionnement

La commande `python -m vigie.annonces` parcourt les annonces de Wouri Marketplace, suit la pagination, ouvre les fiches et collecte les informations disponibles.

La collecte utilise le middleware de politesse et conserve les résultats dans SQLite.

| Étape | Rôle |
|---|---|
| Araignée Scrapy | Suit les liens et produit les données brutes |
| Analyse | Extrait les champs du HTML |
| Validation | Valide les données avec Pydantic |
| Enregistrement | Enregistre les annonces dans SQLite |
| Politique de collecte | Applique les règles de politesse et les réessais |

### Résultats

- 160 annonces collectées.
- 9 partenaires identifiés.
- Données enregistrées dans SQLite.

---

## 9. Mission 3 : rendu dynamique, captures d'écran et API partenaire

### Objectif

La Mission 3 complète la collecte Scrapy en utilisant Playwright pour accéder aux contenus rendus dynamiquement par le navigateur.

Elle permet notamment de récupérer les éléments qui ne sont pas directement disponibles dans le HTML initial.

### Fonctionnalités réalisées

- Automatisation du navigateur avec Playwright.
- Chargement des pages dans leur rendu utilisateur.
- Réalisation de captures d'écran.
- Collecte des informations issues des espaces partenaires.
- Conservation des contrôles et des requêtes associés aux opérations.
- Enregistrement des résultats dans SQLite.

### Tables concernées

| Table | Contenu |
|---|---|
| `captures` | Informations relatives aux captures d'écran |
| `statistiques_partenaires` | Statistiques collectées dans les espaces partenaires |
| `controles` | Informations de contrôle récupérées |
| `requetes` | Traçabilité des requêtes HTTP |

### Résultats obtenus

Lors de la collecte réalisée :

| Élément | Enregistrements |
|---|---:|
| Captures | 160 |
| Statistiques partenaires | 160 |
| Contrôles | 184 |
| Requêtes | 192 |

Ces résultats correspondent au relevé obtenu pendant l'exécution de la Mission 3.

---

## 10. Mission 4 : téléchargement asynchrone des images et Wikimedia Commons

### Objectif

La Mission 4 permet de télécharger les images des annonces Wouri et de constituer une collection complémentaire d'images issues de Wikimedia Commons.

Le téléchargement utilise le client HTTP commun et le module `TelechargeurImages`.

### 10.1. Images Wouri

Le module `vigie/images/telechargement.py` prend en charge :

- Le téléchargement asynchrone avec `asyncio`.
- Les requêtes HTTP avec `httpx2`.
- La gestion des erreurs temporaires et les nouvelles tentatives.
- L'utilisation de l'ETag et de `If-None-Match` pour éviter les téléchargements inutiles.
- La vérification du type MIME et de la taille des images.
- Le téléchargement par flux pour éviter de charger les fichiers entièrement en mémoire.
- Le calcul du SHA-256.
- Le calcul du hash perceptuel.
- L'extraction des métadonnées EXIF : appareil, date de prise de vue et coordonnées GPS lorsqu'elles sont disponibles.
- Le relevé du jeton de contrôle caché dans l'EXIF de chaque image (`ImageDescription`, `controle=…`), enregistré
  dans `controles` avec la source `image`.
- L'enregistrement des résultats dans SQLite.

Le module `vigie/images/collecte.py` assure la collecte des photos référencées dans la table `photos` ; l'ETag connu
est lu dans `images_telechargees`. Commande : `python -m vigie.images` (`--commons` pour Wikimedia Commons).

Corrections du 30/11 (Elie) : `vigie/images/` était exclu par la règle `images/` du `.gitignore` et n'était jamais
arrivé sur GitHub ; la lecture de `photos.etag` (colonne déplacée) faisait planter la collecte ; `imagehash` et
`pillow` manquaient dans `requirements.txt` ; la mention de crédit Commons est maintenant enregistrée (colonne
`credit`). 13 tests ajoutés (`tests/test_images.py`).

### 10.2. Wikimedia Commons

La collecte Commons utilise l'API MediaWiki.

Catégories interrogées :

- `Category:Douala`
- `Category:Yaoundé`
- `Category:Bafoussam`

Fonctionnalités réalisées :

- Recherche des fichiers dans les catégories.
- Gestion de la pagination de l'API.
- Récupération des miniatures de 800 pixels maximum.
- Filtrage des licences.
- Téléchargement asynchrone des images.
- Conservation des informations d'attribution.

Licences acceptées :

| Licence | Acceptée |
|---|---|
| Domaine public | Oui |
| CC0 | Oui |
| CC BY | Oui |
| CC BY-SA | Oui |
| CC BY-NC | Non |
| CC BY-ND | Non |

### 10.3. Attribution et stockage

Les informations d'attribution comprennent :

- Le titre de l'image.
- L'auteur lorsqu'il est renseigné.
- La licence.
- L'URL de la licence.
- La description.
- Le lien vers la page Wikimedia Commons.
- Le chemin local du fichier téléchargé.
- Le SHA-256 et la taille du fichier.

Les attributions sont conservées dans :

`data/commons/attributions.jsonl`

Les données sont également enregistrées dans la table SQLite :

`commons_images`

### 10.4. Résultats obtenus

| Vérification | Résultat |
|---|---:|
| Images Commons enregistrées dans SQLite | 298 |
| Images avec auteur renseigné | 297 |
| Images avec licence | 298 |
| Images avec page Commons | 298 |

Une image ne possède pas de valeur d'auteur renseignée dans les métadonnées récupérées.

---

## 11. Base de données

Les données collectées sont conservées dans la base SQLite configurée par `VIGIE_BASE_DONNEES`.

| Table | Contenu |
|---|---|
| `annonces` | Annonces validées |
| `photos` | Photos référencées par les annonces |
| `partenaires` | Informations des partenaires |
| `photos_partenaires` | Photos associées aux partenaires |
| `captures` | Captures d'écran réalisées avec Playwright |
| `statistiques_partenaires` | Statistiques des espaces partenaires |
| `controles` | Informations de contrôle |
| `rejets` | Annonces ou pages rejetées |
| `requetes` | Journal des requêtes HTTP |
| `commons_images` | Images Wikimedia Commons et informations d'attribution |

---

## 12. Mission 5 : lecture des captures (Elie Majeme)

### Prérequis

| Élément | Installation |
|---|---|
| Tesseract | Ubuntu / WSL : `sudo apt install tesseract-ocr tesseract-ocr-fra` · Windows : installeur UB Mannheim (`C:\Program Files\Tesseract-OCR` est trouvé tout seul) · autre chemin : variable `VIGIE_TESSERACT` |
| Pillow | `pip install -r requirements.txt` (prétraitements des captures) |
| Données | Missions 2 et 3 exécutées (tables `annonces` et `captures`) ; Mission 4 pour les empreintes perceptuelles |

### Commandes

| Besoin | Commande |
|---|---|
| Lire les captures et signaler les annonces suspectes | `.\.venv\Scripts\python.exe -m vigie.lecture` |
| Préparer l'échantillon à relever à la main (30 annonces, bandeaux d'abord) | `.\.venv\Scripts\python.exe -m vigie.lecture --modele-reference reference_a_remplir.csv` |
| Calculer le taux de prix correctement lus | `.\.venv\Scripts\python.exe -m vigie.lecture --reference reference.csv` |
| Changer de prétraitement (volet IA) | `--pretraitement brut \| agrandi \| binarise \| agrandi_binarise \| contraste_local \| combine` |

### Fonctionnement

| Étape | Rôle | Fichier |
|---|---|---|
| OCR | Tesseract en ligne de commande (`--psm 11`, français) après prétraitement | `vigie/lecture/ocr.py` |
| Prix affiché | Montants suivis d'une devise ; le prix du bandeau ou de la photo prime sur la ligne « Prix : » de la fiche | `vigie/lecture/prix.py` |
| Comparaison | `verifications(annonce, prix_saisi, prix_lu, ecart, statut)` : `conforme`, `ecart`, `illisible`, `sans_capture` | `vigie/lecture/verification.py` |
| Photos réutilisées | Distance de Hamming entre empreintes perceptuelles d'annonces différentes (≤ 6 bits) : `photos_similaires` | `vigie/lecture/verification.py` |
| Signalement | `suspicions(annonce, type, detail, date)`, type `prix` ou `photo` ; une suspicion levée disparaît à l'exécution suivante | `vigie/lecture/verification.py` |
| Référence | `reference.csv` (`annonce, prix_affiche, releve_par, date, capture, remarque`), **rempli à la main** | `vigie/lecture/verification.py` |

Pourquoi le bandeau prime : la capture contient aussi la ligne « Prix : … » de la fiche, qui est le prix saisi. Ne lire
qu'elle donnerait toujours « conforme ».

Pourquoi le prétraitement `combine` : au test fonctionnel, Tesseract ignorait le texte posé **sur la photo** (une
promotion incrustée dans l'image passait pour conforme). `contraste_local` le fait ressortir mais rate parfois un
bandeau uni, que `agrandi_binarise` lit bien : la Vigie lit les deux et garde le montant promotionnel le plus fréquent.
Le choix définitif se fera avec le tableau du volet IA, sur `reference.csv`.

Une exécution relancée le même jour met à jour les lignes : aucun doublon dans `verifications` ni `suspicions`.

### Limites

- Les tests utilisent des captures **fabriquées** ; le taux réel se mesure sur les captures du site avec `reference.csv`.
- Un montant mal lu dans le bandeau crée un faux écart : le volet IA mesure précision et rappel des suspicions.
- La détection des photos réutilisées dépend des empreintes perceptuelles de la Mission 4 (`images_telechargees.hash_perceptuel`).

## 13. Mission 6 : mise en production et rapport (Bogni Alexandre)

En cours, sur la branche d'Alex : commande unique qui enchaîne les commandes des missions 2 à 5, étape en échec
journalisée sans interrompre les suivantes, rapport HTML ou Markdown (annonces, images, captures, annonces
signalées avec leur capture, photos GPS, images Commons et leur crédit, erreurs).

---

## 14. Sécurité et versionnement

Les éléments suivants ne doivent jamais être versionnés :

- `.env`
- `groupe.env`
- Les mots de passe et identifiants personnels.
- Les bases SQLite générées localement.
- Les fichiers d'images téléchargés et les captures générées, sauf demande explicite de partage.

Les scripts sources, les tests, la documentation et les fichiers de configuration sans secrets doivent être versionnés sur Git.

