# Kit Gouvernance SaaS configurable

Ce kit est construit à partir du projet transmis. Il ne rend **pas** le renouvellement par tiers obligatoire.

## Fonctionnalités

- configuration propre à chaque association ;
- modes : aucun cycle, intégral, tiers, moitié, collèges, personnalisé ;
- sièges facultatifs ;
- historique des mandats et sorties ;
- siège vacant possible sans remplacement ;
- cooptation facultative ;
- reprise du reliquat du mandat remplacé ;
- fonctions indépendantes : le coopté ne reprend pas automatiquement le poste ;
- ratification en AG paramétrable et historisée ;
- fonctions cloisonnées par association SaaS ;
- correction explicite de la sauvegarde ManyToMany des fonctions.

## Installation

Depuis une branche Git dédiée :

```powershell
git switch -c feature/gouvernance-saas
Copy-Item .\db.sqlite3 .\db_avant_gouvernance_saas.sqlite3
```

Copier le contenu du dossier `club/` du kit dans le dossier `club/` du projet, puis :

```powershell
python manage.py check
python manage.py migrate
python manage.py makemigrations --check
python manage.py test club.tests
```

## Configuration initiale

Ouvrir : **Conseil → Paramètres**.

Pour une association sans tiers sortant, conserver `Aucun cycle automatique` ou choisir `Renouvellement intégral`.

Activer `Gérer des sièges distincts` uniquement lorsque les statuts ou le fonctionnement réel nécessitent le suivi des vacances et reliquats de mandat.
