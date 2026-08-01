# Phase 1 — Fondation de l'architecture modulaire

## Objectif

Réduire progressivement le couplage de `club/views.py`, `club/forms.py` et `club/models.py` sans casser la version stable.

## Règles de dépendance

- `domain/` : règles pures, sans Django HTTP.
- `selectors/` : lectures ORM uniquement, sans écriture.
- `services/` : opérations métier transactionnelles, sans rendu HTML.
- `application/` : cas d'utilisation et orchestration.
- `views.py` : adaptation HTTP uniquement.
- `forms.py` : validation de saisie uniquement.

## Stratégie de migration

1. Ajouter des tests de caractérisation autour d'une vue existante.
2. Extraire les requêtes vers un sélecteur.
3. Extraire les écritures vers un service.
4. Conserver les noms de routes et templates.
5. Lancer les contrôles Django et les tests.
6. Commit atomique par module.

## Premier périmètre conseillé

1. Adhésions et renouvellements.
2. Adhérents et anti-doublons.
3. Saisons.
4. Manifestations.
5. Séances et présences.
6. Statistiques.

Cette phase est volontairement non destructive : aucun modèle, champ, URL ou template n'est supprimé.
