$ErrorActionPreference = "Stop"
python manage.py check
python manage.py makemigrations --check
python manage.py test
Write-Host "Validation Phase 1 réussie." -ForegroundColor Green
