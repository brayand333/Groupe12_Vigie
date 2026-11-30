# Répartition des tâches

**Règle du sujet :** chaque membre commite **son propre travail, sous son nom**. L'enseignant interroge ensuite
chaque membre individuellement, sur n'importe quelle partie du projet.

## Configuration de l'identité Git (une fois par machine)

```powershell
git config user.name "Prénom Nom"
git config user.email "adresse utilisée sur GitHub ou GitLab"
```

## Tâches

| Membre | Tâche | Livrable dans le dépôt | Critère de réussite | État |
|---|---|---|---|---|
| Chef de groupe | Mission 1, module commun | `vigie/commun/`, `tests/test_commun.py` | 21 tests passent | Fait |
| Mokala Ryan | Mission 2, projet Scrapy et modèle Pydantic `Annonce` | `vigie/annonces/` | Rejets journalisés, aucun doublon après deux exécutions | À faire |
| Rayan (simonrayan02), corrections Elie Majeme | Mission 4, téléchargeur : type, taille, ETag, SHA-256 | `vigie/images/` | Un fichier qui n'est pas une image est refusé | Fait (PR #3) ; code publié et corrigé le 30/11, testé (`tests/test_images.py`) |
| Elie Majeme | Mission 5, `reference.csv` puis lecture OCR | `reference.csv`, `vigie/lecture/` | Taux de prix correctement lus calculé sur 30 annonces | Code et tests faits ; `reference.csv` à relever à la main sur les captures du site |
| À répartir | Volet ASI : mesures, purge, sauvegarde, planification | `vigie/exploitation/` | Voir le sujet, § 5 | À faire |
| Bogni Alexandre | Mission 6 : commande unique et rapport | `vigie/__main__.py`, `vigie/rapport/` | Deuxième exécution sans doublon | En cours (branche d'Alex) |

## Consignes pour tous

| Consigne | Pourquoi |
|---|---|
| Des petits commits, avec un message clair | L'historique est évalué |
| Ne jamais commiter `.env` ni `groupe.env` | Ils contiennent des identifiants |
| Lancer `git status` avant chaque commit | Vérifier ce qui part |
| Comprendre tout le dépôt, pas seulement sa partie | Interrogation individuelle à la soutenance |
