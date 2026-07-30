# Running Club Croisicais — édition consolidée

Cette archive ajoute une couche d'exploitation propre : `.gitignore`, scripts de sauvegarde, exemples systemd/nginx et guide production. La logique métier n'a pas été modifiée.

Voir aussi : `README_PRODUCTION.md`.

---

# Running Club Croisicais — V9.1

Version complète améliorée :

- tableau de bord avec checklist de démarrage et progression du parcours utilisateur ;
- parcours clarifié : association → saison → activités → adhérents → adhésions → inscriptions → lieux → séances ;
- séances absentes/supprimées mieux gérées : retour vers la liste avec message au lieu d’une impasse 404 brute ;
- alias d’URL avec accent `séances` pour éviter les erreurs de saisie manuelle ;
- rappel renforcé : le pointage ne montre que les adhérents inscrits à l’activité à la date exacte de séance ;
- conservation des règles V9.0 : lieux de rendez-vous distincts des lieux réels de séance, déclaration puis visualisation puis pointage.

---

# Running Club Croisicais — V9.0

Version complète avec parcours séances optimisé :

1. gérer les lieux de rendez-vous et les lieux réels de séance / spots ;
2. déclarer une séance avec club, saison, activité, RDV et spot obligatoires ;
3. visualiser la séance déclarée ;
4. préparer le sondage WhatsApp ;
5. pointer uniquement les adhérents inscrits à l’activité à la date de séance.

Règle de pointage renforcée : un adhérent dont l’inscription à l’activité commence après la date de séance n’apparaît pas dans la liste de pointage.

---

# Running Club Croisicais — V7.2 optimisée

Version complète intégrant :

- interface club responsive web/mobile ;
- saisons, activités, adhérents et inscriptions en liste ;
- conseil d'administration issu des adhérents ;
- événements club avec réponses sécurisées ;
- course nature, services et bénévoles internes/externes ;
- séances déclarées séparément du pointage ;
- module sondage de séance avec annonce WhatsApp ;
- réponse adhérent via lien sécurisé Oui / Non ;
- covoiturage proposé/recherché ;
- pique-nique affiché uniquement quand la séance le prévoit ;
- préremplissage du pointage : Oui = Présent, Non = Excusé, sans réponse = à vérifier ;
- rôles et permissions en français.

## Installation propre en développement

```powershell
Remove-Item .\db.sqlite3 -Force
Remove-Item .\club\migrations\0*.py -Force
New-Item -ItemType File .\club\migrations\__init__.py -Force

python manage.py makemigrations club
python manage.py migrate
python manage.py creer_roles_club
python manage.py createsuperuser
python manage.py test club
python manage.py runserver
```

Ensuite :

- admin Django : http://127.0.0.1:8000/admin/
- interface club : http://127.0.0.1:8000/club/

Dans l'admin Django, mettre l'utilisateur dans le groupe **Club - Administrateur**.

## Sondage séance

1. Déclarer la séance dans **Séances**.
2. Aller dans **Sondages WhatsApp**.
3. Préparer le message.
4. Copier l'annonce dans WhatsApp.
5. Transmettre les liens personnels aux adhérents concernés.
6. Les réponses préremplissent le pointage.
7. Le responsable ajuste ensuite les changements de dernière minute.

Le pique-nique est optionnel et n'apparaît que si la séance est marquée comme telle.


## V7.4 - Navigation design

Cette version conserve la logique métier V7.3 et remplace le menu linéaire par une navigation latérale avec sous-menus : Association, Adhérents, Séances, Événements, Pilotage et Administration. Le menu devient responsive avec un menu compact sur mobile. Aucune migration supplémentaire n'est nécessaire pour cette évolution visuelle.


## V7.5
- Ajout groupé des membres du conseil depuis les adhérents importés.
- Liste alphabétique des adhérents actifs/invités.
- Boutons tout sélectionner / tout décocher.


## V7.8

- Redirection automatique de `/` vers `/club/`.
- Recherche intelligente multi-mots sur les listes d’adhérents et le conseil d’administration.
- Tri alphabétique systématique des adhérents, coachs et listes déroulantes.
- Libellé homogène des adhérents dans les formulaires : `NOM Prénom — email`.
- Masques/aides sur email, téléphone et champs usuels.


## Correctif V7.9

- Sécurisation de l'inscription groupée : les dates individuelles hors saison sont corrigées dans les bornes de la saison au lieu de provoquer une erreur serveur.
- Les champs date affichent maintenant les bornes min/max de la saison sportive.


## V8.0 correctifs fonctionnels

Cette version corrige :

- Conseil d’administration : recherche intelligente avant ajout d’un membre, modification fiable, liste actualisée après enregistrement.
- Conseil d’administration : classement par fonction la plus haute puis ordre alphabétique. Les ordres restent modifiables dans les fonctions.
- Séances : enregistrement explicite des champs et des coachs lors de la création/modification.
- Statistiques : refonte des KPI globaux, par activité et par adhérent. Les séances annulées et les statuts « Non concerné » sont exclus des calculs.
- Listes adhérents/coachs : tri alphabétique NOM, prénom, email, avec libellés plus lisibles.

Après remplacement :

```powershell
python manage.py test club
python manage.py runserver
```

Si vous repartez à blanc :

```powershell
Remove-Item .\db.sqlite3 -Force
Remove-Item .\club\migrations\0*.py -Force
New-Item -ItemType File .\club\migrations\__init__.py -Force
python manage.py makemigrations club
python manage.py migrate
python manage.py creer_roles_club
python manage.py createsuperuser
python manage.py test club
python manage.py runserver
```


## V8.2 - Parcours conseil optimisé

Le parcours utilisateur du conseil d’administration a été amélioré :

1. Importer ou créer les adhérents depuis les écrans du conseil.
2. Préparer les fonctions du conseil.
3. Ajouter les membres individuellement ou en ajout groupé.

Les pages du conseil affichent maintenant des alertes et des boutons d’action directs si aucun adhérent actif/invité n’est disponible. Le menu met aussi les adhérents et l’import avant le conseil pour éviter de chercher l’import Google Contacts plus loin dans l’application.


## Parcours utilisateur conseillé V8.3

1. Vérifier ou modifier la fiche association.
2. Créer la saison sportive active.
3. Créer les activités.
4. Importer les adhérents depuis Google Contacts ou les créer manuellement.
5. Inscrire les adhérents aux activités de la saison.
6. Créer les fonctions puis les membres du conseil d’administration.
7. Déclarer les séances, préparer les sondages WhatsApp puis pointer les présences.
8. Suivre les statistiques, relances, exports et sauvegardes.

Le menu de l’application respecte cet ordre pour éviter de chercher l’import ou les saisons plus loin dans l’interface.


## V8.5 - Adhésions saisonnières et conseil renforcé

Cette version ajoute :

- le module `AdhesionSaison` pour distinguer l'identité permanente de l'adhérent et son adhésion/réadhésion pour une saison ;
- la date de début d'activité par défaut devient la date d'adhésion/réadhésion à la saison ;
- l'inscription groupée affiche la date d'adhésion club de la saison et empêche une activité avant cette date ;
- un écran de renouvellement groupé des adhésions saisonnières ;
- un conseil d'administration enrichi : tiers sortant, cooptation, validation AG, statut du mandat et mode d'entrée ;
- un parcours utilisateur optimisé : saison -> adhésions -> activités -> conseil -> séances -> pointage.

Après remplacement complet :

```powershell
Remove-Item .\db.sqlite3 -Force -ErrorAction SilentlyContinue
Remove-Item .\club\migrations\0*.py -Force -ErrorAction SilentlyContinue
New-Item -ItemType File .\club\migrations\__init__.py -Force
python manage.py makemigrations club
python manage.py migrate
python manage.py creer_roles_club
python manage.py createsuperuser
python manage.py test club
python manage.py runserver
```


## V8.5

Ajout de la vue `Inscriptions → Liste par activité / saison` avec recherche intelligente, filtres saison/activité/statut/adherent, synthèse par activité et export CSV réimportable dans un tableur.

## V8.6 — Retrait sécurisé d'une activité

Cette version ajoute la règle métier suivante :

- si un adhérent n'a aucun pointage/statistique pour une activité et une saison, son inscription à l'activité peut être supprimée physiquement ;
- si des pointages existent déjà, l'inscription n'est pas supprimée : elle est clôturée avec une date de fin et rendue inactive, afin de préserver les statistiques et l'historique.

Pages concernées :

- `/club/inscriptions/`
- `/club/inscriptions/par-activite/`
- `/club/inscriptions/<id>/retirer/`
- `/club/inscriptions/groupe/`


## V8.8 - Lieux de rendez-vous et lieux réels de séance

Une séance distingue désormais clairement :

- le lieu de rendez-vous / point de rassemblement ;
- le lieu réel de séance / spot / parcours.

Exemple : Nordic Tonic du 08/05/2026 avec rendez-vous au Château d'eau au Croisic et séance en forêt d'Escoublac à La Baule.

Les lieux par défaut créés par `python manage.py creer_roles_club` incluent maintenant :

- Château d'eau — type lieu de rendez-vous ;
- Forêt d'Escoublac — type lieu réel de séance / spot.

Lorsqu'un lieu enregistré est sélectionné dans une séance, le texte affiché et les messages WhatsApp sont resynchronisés lors de chaque modification afin d'éviter qu'une ancienne valeur reste affichée.

## V8.9 — déclaration de séance renforcée

- Déclaration de séance possible seulement si club, saison, activité, lieu de rendez-vous et lieu réel de séance/spot existent.
- Formulaire séance avec listes déroulantes obligatoires pour les lieux RDV et spots.
- Recherche rapide intégrée sur les listes déroulantes principales du formulaire séance.
- Conservation renforcée de la date déclarée lors de la modification.
- Distinction métier explicite : lieu de rendez-vous ≠ lieu réel de séance.
