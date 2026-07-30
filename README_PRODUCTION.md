# Guide production — gestion-r2c

## Emplacement serveur

```bash
/var/www/gestion-r2c
```

## Commandes utiles

Créer un administrateur Django :

```bash
cd /var/www/gestion-r2c
./venv/bin/python manage.py createsuperuser
```

Vérifier l'application :

```bash
cd /var/www/gestion-r2c
./venv/bin/python manage.py check --deploy
```

Sauvegarder la base SQLite :

```bash
cd /var/www/gestion-r2c
./scripts/backup_sqlite.sh
```

## Sauvegarde automatique conseillée

Ouvrir la crontab root :

```bash
crontab -e
```

Ajouter une sauvegarde quotidienne à 03h15 :

```cron
15 3 * * * APP_DIR=/var/www/gestion-r2c BACKUP_DIR=/root/sauvegardes-gestion-r2c /var/www/gestion-r2c/scripts/backup_sqlite.sh >> /var/log/gestion-r2c-backup.log 2>&1
```

## Variables `.env` recommandées

Ne pas envoyer ce fichier publiquement.

```env
DJANGO_SECRET_KEY=CHANGER_CETTE_VALEUR
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=gestion.runningclubcroisicais.com,168.231.76.77
DJANGO_CSRF_TRUSTED_ORIGINS=https://gestion.runningclubcroisicais.com
```

## Déploiement

Des exemples sont fournis dans `deploy/` :

- `gestion-r2c.service.example` pour systemd/gunicorn ;
- `nginx-gestion-r2c.conf.example` pour nginx.

Ils doivent être adaptés avant installation.
