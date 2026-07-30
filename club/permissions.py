from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ROLE_ADMIN = 'Club - Administrateur'
ROLE_PRESIDENT = 'Club - Président'
ROLE_SECRETAIRE = 'Club - Secrétaire'
ROLE_COACH = 'Club - Coach'
ROLE_LECTEUR = 'Club - Lecteur'

PERMISSIONS = {
    'dashboard': 'Voir le tableau de bord',
    'association_view': 'Voir la fiche association',
    'association_change': 'Modifier la fiche association',
    'adherents_view': 'Voir les adhérents',
    'adherents_change': 'Créer/modifier les adhérents',
    'adherents_delete': 'Supprimer un adhérent non pointé',
    'saisons_change': 'Créer/modifier les saisons sportives',
    'activites_change': 'Créer/modifier les activités',
    'inscriptions_view': 'Voir les inscriptions aux activités',
    'inscriptions_change': 'Créer/modifier les inscriptions aux activités',
    'conseil_view': "Voir le conseil d'administration",
    'conseil_change': "Créer/modifier le conseil d'administration",
    'evenements_view': 'Voir les événements club',
    'evenements_change': 'Créer/modifier les événements club',
    'course_nature_view': 'Voir la course nature',
    'course_nature_change': 'Créer/modifier la course nature',
    'seances_view': 'Voir les séances',
    'seances_change': 'Créer/modifier les séances',
    'sondages_view': 'Voir les sondages WhatsApp des séances',
    'sondages_change': 'Préparer les messages de sondage WhatsApp',
    'pointage': 'Pointer une séance',
    'seances_cancel': 'Annuler une séance',
    'seances_close': 'Clôturer une séance',
    'stats_view': 'Voir les statistiques',
    'relances_view': 'Voir les relances',
    'import_contacts': 'Importer des contacts',
    'export_data': 'Exporter les données',
    'reset_app': "Remettre l'application à blanc",
    'admin_access': "Accéder à l'administration Django",
}

ROLE_PERMISSIONS = {
    ROLE_ADMIN: set(PERMISSIONS),
    ROLE_PRESIDENT: set(PERMISSIONS) - {'reset_app'},
    ROLE_SECRETAIRE: {
        'dashboard','association_view','adherents_view','adherents_change','adherents_delete',
        'saisons_change','activites_change','inscriptions_view','inscriptions_change','conseil_view','conseil_change',
        'evenements_view','evenements_change','course_nature_view','course_nature_change',
        'seances_view','seances_change','sondages_view','sondages_change','pointage','seances_cancel','seances_close','stats_view','relances_view',
        'import_contacts','export_data'
    },
    ROLE_COACH: {
        'dashboard','association_view','adherents_view','inscriptions_view','conseil_view','evenements_view',
        'course_nature_view','course_nature_change','seances_view','sondages_view','sondages_change','pointage','seances_cancel','seances_close','stats_view'
    },
    ROLE_LECTEUR: {
        'dashboard','association_view','adherents_view','inscriptions_view','conseil_view','evenements_view',
        'course_nature_view','seances_view','sondages_view','stats_view','relances_view'
    },
}


def user_has_club_permission(user, permission):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    names = set(user.groups.values_list('name', flat=True))
    return any(permission in ROLE_PERMISSIONS.get(name, set()) for name in names)


def club_permission_required(permission):
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not user_has_club_permission(request.user, permission):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
