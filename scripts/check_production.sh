#!/usr/bin/env bash
set -euo pipefail
cd "${APP_DIR:-/var/www/gestion-r2c}"

./venv/bin/python manage.py check --deploy
./venv/bin/python manage.py showmigrations
./venv/bin/python manage.py collectstatic --noinput

echo "Contrôles production terminés."
