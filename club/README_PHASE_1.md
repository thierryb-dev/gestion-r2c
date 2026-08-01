# GestionR2C — Pack Phase 1 Architecture

Ce pack est conçu pour être appliqué sur la branche stable `feature/saas-foundation`.
Il est **additif** et ne remplace pas les fichiers métier existants.

## Installation

Depuis la racine du projet :

```powershell
& ".\INSTALLER_PHASE_1.ps1" -ProjectRoot "."
```

## Validation

```powershell
python manage.py check
python manage.py makemigrations --check
python manage.py test
```

## Branche recommandée

```powershell
git switch -c refactor/architecture-phase-1
```

Consultez `docs/architecture/PHASE_1.md` avant de déplacer une fonctionnalité existante.
