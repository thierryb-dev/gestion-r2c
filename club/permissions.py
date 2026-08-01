"""Rôles et permissions fonctionnelles de l'application ``club``.

Les groupes Django portent les rôles fonctionnels. L'isolation des données
repose sur l'organisation active placée sur ``request.organization`` par le
middleware SaaS.

Pour les utilisateurs ordinaires, aucune permission métier n'est accordée si
l'organisation, le club associé ou le club actif sont absents.
"""

from __future__ import annotations

import logging
from enum import StrEnum
from functools import wraps
from typing import Final, Iterable

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest
from django.views.decorators.cache import never_cache


logger = logging.getLogger(__name__)


class ClubRole(StrEnum):
    """Rôles fonctionnels portés par les groupes Django."""

    ADMIN = "Club - Administrateur"
    PRESIDENT = "Club - Président"
    SECRETAIRE = "Club - Secrétaire"
    COACH = "Club - Coach"
    LECTEUR = "Club - Lecteur"


class ClubPermission(StrEnum):
    """Permissions fonctionnelles reconnues par l'application."""

    DASHBOARD = "dashboard"
    ASSOCIATION_VIEW = "association_view"
    ASSOCIATION_CHANGE = "association_change"
    ADHERENTS_VIEW = "adherents_view"
    ADHERENTS_CHANGE = "adherents_change"
    ADHERENTS_DELETE = "adherents_delete"
    SAISONS_CHANGE = "saisons_change"
    ACTIVITES_CHANGE = "activites_change"
    INSCRIPTIONS_VIEW = "inscriptions_view"
    INSCRIPTIONS_CHANGE = "inscriptions_change"
    CONSEIL_VIEW = "conseil_view"
    CONSEIL_CHANGE = "conseil_change"
    EVENEMENTS_VIEW = "evenements_view"
    EVENEMENTS_CHANGE = "evenements_change"
    COURSE_NATURE_VIEW = "course_nature_view"
    COURSE_NATURE_CHANGE = "course_nature_change"
    SEANCES_VIEW = "seances_view"
    SEANCES_CHANGE = "seances_change"
    SONDAGES_VIEW = "sondages_view"
    SONDAGES_CHANGE = "sondages_change"
    POINTAGE = "pointage"
    SEANCES_CANCEL = "seances_cancel"
    SEANCES_CLOSE = "seances_close"
    STATS_VIEW = "stats_view"
    RELANCES_VIEW = "relances_view"
    IMPORT_CONTACTS = "import_contacts"
    EXPORT_DATA = "export_data"
    RESET_APP = "reset_app"
    ADMIN_ACCESS = "admin_access"


ROLE_ADMIN: Final[str] = ClubRole.ADMIN.value
ROLE_PRESIDENT: Final[str] = ClubRole.PRESIDENT.value
ROLE_SECRETAIRE: Final[str] = ClubRole.SECRETAIRE.value
ROLE_COACH: Final[str] = ClubRole.COACH.value
ROLE_LECTEUR: Final[str] = ClubRole.LECTEUR.value


CLUB_ROLES: Final[frozenset[str]] = frozenset(role.value for role in ClubRole)


PERMISSIONS: Final[dict[str, str]] = {
    ClubPermission.DASHBOARD.value: "Voir le tableau de bord",
    ClubPermission.ASSOCIATION_VIEW.value: "Voir la fiche association",
    ClubPermission.ASSOCIATION_CHANGE.value: "Modifier la fiche association",
    ClubPermission.ADHERENTS_VIEW.value: "Voir les adhérents",
    ClubPermission.ADHERENTS_CHANGE.value: "Créer/modifier les adhérents",
    ClubPermission.ADHERENTS_DELETE.value: "Supprimer un adhérent non pointé",
    ClubPermission.SAISONS_CHANGE.value: "Créer/modifier les saisons sportives",
    ClubPermission.ACTIVITES_CHANGE.value: "Créer/modifier les activités",
    ClubPermission.INSCRIPTIONS_VIEW.value: "Voir les inscriptions aux activités",
    ClubPermission.INSCRIPTIONS_CHANGE.value: "Créer/modifier les inscriptions aux activités",
    ClubPermission.CONSEIL_VIEW.value: "Voir le conseil d'administration",
    ClubPermission.CONSEIL_CHANGE.value: "Créer/modifier le conseil d'administration",
    ClubPermission.EVENEMENTS_VIEW.value: "Voir les événements club",
    ClubPermission.EVENEMENTS_CHANGE.value: "Créer/modifier les événements club",
    ClubPermission.COURSE_NATURE_VIEW.value: "Voir la course nature",
    ClubPermission.COURSE_NATURE_CHANGE.value: "Créer/modifier la course nature",
    ClubPermission.SEANCES_VIEW.value: "Voir les séances",
    ClubPermission.SEANCES_CHANGE.value: "Créer/modifier les séances",
    ClubPermission.SONDAGES_VIEW.value: "Voir les sondages WhatsApp des séances",
    ClubPermission.SONDAGES_CHANGE.value: "Préparer les messages de sondage WhatsApp",
    ClubPermission.POINTAGE.value: "Pointer une séance",
    ClubPermission.SEANCES_CANCEL.value: "Annuler une séance",
    ClubPermission.SEANCES_CLOSE.value: "Clôturer une séance",
    ClubPermission.STATS_VIEW.value: "Voir les statistiques",
    ClubPermission.RELANCES_VIEW.value: "Voir les relances",
    ClubPermission.IMPORT_CONTACTS.value: "Importer des contacts",
    ClubPermission.EXPORT_DATA.value: "Exporter les données",
    ClubPermission.RESET_APP.value: "Remettre l'application à blanc",
    ClubPermission.ADMIN_ACCESS.value: "Accéder à l'administration Django",
}


ALL_PERMISSIONS: Final[frozenset[str]] = frozenset(PERMISSIONS)


ROLE_PERMISSIONS: Final[dict[str, frozenset[str]]] = {
    ROLE_ADMIN: ALL_PERMISSIONS,
    ROLE_PRESIDENT: ALL_PERMISSIONS - {ClubPermission.RESET_APP.value},
    ROLE_SECRETAIRE: frozenset(
        {
            ClubPermission.DASHBOARD.value,
            ClubPermission.ASSOCIATION_VIEW.value,
            ClubPermission.ADHERENTS_VIEW.value,
            ClubPermission.ADHERENTS_CHANGE.value,
            ClubPermission.ADHERENTS_DELETE.value,
            ClubPermission.SAISONS_CHANGE.value,
            ClubPermission.ACTIVITES_CHANGE.value,
            ClubPermission.INSCRIPTIONS_VIEW.value,
            ClubPermission.INSCRIPTIONS_CHANGE.value,
            ClubPermission.CONSEIL_VIEW.value,
            ClubPermission.CONSEIL_CHANGE.value,
            ClubPermission.EVENEMENTS_VIEW.value,
            ClubPermission.EVENEMENTS_CHANGE.value,
            ClubPermission.COURSE_NATURE_VIEW.value,
            ClubPermission.COURSE_NATURE_CHANGE.value,
            ClubPermission.SEANCES_VIEW.value,
            ClubPermission.SEANCES_CHANGE.value,
            ClubPermission.SONDAGES_VIEW.value,
            ClubPermission.SONDAGES_CHANGE.value,
            ClubPermission.POINTAGE.value,
            ClubPermission.SEANCES_CANCEL.value,
            ClubPermission.SEANCES_CLOSE.value,
            ClubPermission.STATS_VIEW.value,
            ClubPermission.RELANCES_VIEW.value,
            ClubPermission.IMPORT_CONTACTS.value,
            ClubPermission.EXPORT_DATA.value,
        }
    ),
    ROLE_COACH: frozenset(
        {
            ClubPermission.DASHBOARD.value,
            ClubPermission.ASSOCIATION_VIEW.value,
            ClubPermission.ADHERENTS_VIEW.value,
            ClubPermission.INSCRIPTIONS_VIEW.value,
            ClubPermission.CONSEIL_VIEW.value,
            ClubPermission.EVENEMENTS_VIEW.value,
            ClubPermission.COURSE_NATURE_VIEW.value,
            ClubPermission.COURSE_NATURE_CHANGE.value,
            ClubPermission.SEANCES_VIEW.value,
            ClubPermission.SONDAGES_VIEW.value,
            ClubPermission.SONDAGES_CHANGE.value,
            ClubPermission.POINTAGE.value,
            ClubPermission.SEANCES_CANCEL.value,
            ClubPermission.SEANCES_CLOSE.value,
            ClubPermission.STATS_VIEW.value,
        }
    ),
    ROLE_LECTEUR: frozenset(
        {
            ClubPermission.DASHBOARD.value,
            ClubPermission.ASSOCIATION_VIEW.value,
            ClubPermission.ADHERENTS_VIEW.value,
            ClubPermission.INSCRIPTIONS_VIEW.value,
            ClubPermission.CONSEIL_VIEW.value,
            ClubPermission.EVENEMENTS_VIEW.value,
            ClubPermission.COURSE_NATURE_VIEW.value,
            ClubPermission.SEANCES_VIEW.value,
            ClubPermission.SONDAGES_VIEW.value,
            ClubPermission.STATS_VIEW.value,
            ClubPermission.RELANCES_VIEW.value,
        }
    ),
}


def normalize_permission(permission: str | ClubPermission) -> str:
    """Retourne la valeur texte d'une permission."""

    if isinstance(permission, ClubPermission):
        return permission.value
    return str(permission)


def get_request_club(request: HttpRequest):
    """Retourne le club actif du tenant courant, sinon ``None``."""

    organization = getattr(request, "organization", None)
    if organization is None:
        return None

    club = getattr(organization, "legacy_club", None)
    if club is None:
        return None

    if getattr(club, "actif", True) is False:
        return None

    return club


def get_user_club_roles(user) -> frozenset[str]:
    """Retourne les rôles club et les mémorise pendant la requête."""

    cache_attribute = "_club_role_names_cache"
    cached_roles = getattr(user, cache_attribute, None)
    if cached_roles is not None:
        return cached_roles

    role_names = frozenset(
        user.groups.filter(name__in=CLUB_ROLES).values_list("name", flat=True)
    )
    setattr(user, cache_attribute, role_names)
    return role_names


def get_user_club_permissions(user) -> frozenset[str]:
    """Agrège les permissions de tous les rôles club de l'utilisateur."""

    permissions: set[str] = set()
    for role_name in get_user_club_roles(user):
        permissions.update(ROLE_PERMISSIONS.get(role_name, frozenset()))
    return frozenset(permissions)


def user_has_club_permission(
    user,
    permission: str | ClubPermission,
    request: HttpRequest | None = None,
) -> bool:
    """Vérifie une permission fonctionnelle dans le tenant actif."""

    permission_value = normalize_permission(permission)

    if permission_value not in PERMISSIONS:
        return False

    if not getattr(user, "is_authenticated", False):
        return False

    if getattr(user, "is_superuser", False):
        return True

    if request is not None and get_request_club(request) is None:
        return False

    return permission_value in get_user_club_permissions(user)


def _client_ip(request: HttpRequest) -> str:
    """Retourne une adresse IP exploitable pour les journaux."""

    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()
    return request.META.get("REMOTE_ADDR", "") or "inconnue"


def _log_permission_denied(request: HttpRequest, permission: str) -> None:
    """Journalise un refus sans exposer d'information sensible."""

    club = get_request_club(request)
    logger.warning(
        "Permission club refusée",
        extra={
            "club_permission": permission,
            "user_id": getattr(request.user, "pk", None),
            "username": getattr(request.user, "get_username", lambda: "")(),
            "club_id": getattr(club, "pk", None),
            "path": request.path,
            "method": request.method,
            "ip": _client_ip(request),
        },
    )


def club_permission_required(permission: str | ClubPermission):
    """Décore une vue en exigeant une permission et un tenant valide."""

    permission_value = normalize_permission(permission)
    if permission_value not in PERMISSIONS:
        raise ValueError(f"Permission club inconnue : {permission_value}")

    def decorator(view_func):
        @login_required
        @never_cache
        @wraps(view_func)
        def wrapped(request: HttpRequest, *args, **kwargs):
            if not user_has_club_permission(
                request.user,
                permission_value,
                request=request,
            ):
                _log_permission_denied(request, permission_value)
                raise PermissionDenied(
                    "Vous ne disposez pas des droits nécessaires pour cette action."
                )

            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


def any_club_permission_required(
    permissions: Iterable[str | ClubPermission],
):
    """Décore une vue lorsqu'au moins une permission est suffisante."""

    normalized = tuple(normalize_permission(permission) for permission in permissions)
    unknown = [permission for permission in normalized if permission not in PERMISSIONS]
    if unknown:
        raise ValueError(
            "Permissions club inconnues : " + ", ".join(sorted(unknown))
        )

    def decorator(view_func):
        @login_required
        @never_cache
        @wraps(view_func)
        def wrapped(request: HttpRequest, *args, **kwargs):
            granted = any(
                user_has_club_permission(
                    request.user,
                    permission,
                    request=request,
                )
                for permission in normalized
            )
            if not granted:
                _log_permission_denied(request, " | ".join(normalized))
                raise PermissionDenied(
                    "Vous ne disposez pas des droits nécessaires pour cette action."
                )

            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator