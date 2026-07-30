#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/var/www/gestion-r2c}"
BACKUP_DIR="${BACKUP_DIR:-/root/sauvegardes-gestion-r2c}"
DATE="$(date +%Y-%m-%d_%H-%M-%S)"

mkdir -p "$BACKUP_DIR"
cd "$APP_DIR"

if [ ! -f db.sqlite3 ]; then
  echo "ERREUR: db.sqlite3 introuvable dans $APP_DIR" >&2
  exit 1
fi

sqlite3 db.sqlite3 ".backup '$BACKUP_DIR/db_$DATE.sqlite3'"
tar -czf "$BACKUP_DIR/code_$DATE.tar.gz" \
  --exclude='venv' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='staticfiles' \
  --exclude='media' \
  .

find "$BACKUP_DIR" -type f -mtime +30 -delete

echo "Sauvegarde terminée dans $BACKUP_DIR"
