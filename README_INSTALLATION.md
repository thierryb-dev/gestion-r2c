# Pack SaaS Associations V3.1

## Correction essentielle par rapport au pack précédent

L’erreur `table club_adhesionsaison has no column named profil` signifie que le
modèle Python a été copié, mais que la migration ajoutant les colonnes `profil`
et `inclure_statistiques` n’était pas présente dans `club/migrations/` au moment
où Django a construit la base de tests.

Ce pack conserve donc **l’arborescence exacte du projet** :

```text
club/
  models.py
  forms.py
  views.py
  tests.py
  migrations/
    0006_adhesions_profils_statistiques.py
  templates/club/
    fiche_adherent.html
    liste_adhesions_saison.html
    formulaire_adhesion_saison.html
    confirmation.html
```

## Installation automatique recommandée

Décompresser le pack dans un dossier, ouvrir PowerShell à la racine du projet
(où se trouve `manage.py`), puis lancer :

```powershell
& "CHEMIN_DU_PACK\INSTALLER.ps1" -ProjectRoot "."
```

Le script sauvegarde les fichiers actuels et `db.sqlite3`, puis copie chaque
fichier dans son emplacement exact.

## Commandes obligatoires après copie

Dans cet ordre précis :

```powershell
python manage.py check
python manage.py showmigrations club
python manage.py migrate
python manage.py makemigrations club --check
python manage.py test club.tests
```

Après `migrate`, `showmigrations` doit afficher :

```text
[X] 0006_adhesions_profils_statistiques
```

## Vérification physique des colonnes

```powershell
python manage.py shell
```

Puis :

```python
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute('PRAGMA table_info("club_adhesionsaison")')
    print([row[1] for row in cursor.fetchall()])
```

La liste doit contenir :

```text
profil
inclure_statistiques
```

## Modèle métier générique

- `Adherent` : identité permanente de la personne.
- `AdhesionSaison` : lien administratif avec l’association pour une saison ou un exercice.
- `InscriptionActivite` : inscription facultative à une activité.
- `Presence` : participation aux séances régulières.

Une personne peut donc être membre sans activité. Les profils ponctuels,
invités et membres de soutien sont exclus des statistiques régulières par
défaut.

## Multi-association

Toutes les recherches et écritures restent limitées au `Club` relié à
l’`Organization` active. Aucune donnée n’est partagée entre tenants.
