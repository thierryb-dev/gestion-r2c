# Mise à jour V3.2 — parcours saisonnier et anti-doublons

Cette version part du projet fourni et n'ajoute aucun champ de base de données.
Elle nécessite cependant que la migration `0006_adhesions_profils_statistiques`
soit appliquée avant utilisation.

## Installation

1. Sauvegarder `db.sqlite3`.
2. Copier le contenu du dossier `club/` fourni sur le dossier `club/` du projet.
3. Exécuter :

```powershell
python manage.py check
python manage.py migrate
python manage.py makemigrations club --check
python manage.py test club.tests
```

## Fonctionnalités

- assistant de préparation de saison ;
- renouvellement et non-renouvellement sur un écran unique ;
- date de début de saison proposée par défaut ;
- profils recopiés automatiquement ;
- anti-doublons par email, téléphone et identité ;
- isolation stricte entre associations SaaS ;
- documentation dans `docs/PARCOURS_SAISON.md`.
