"""Context processors partagés par les templates de l'application club.

Ce module centralise trois responsabilités :

- l'exposition des permissions fonctionnelles de l'utilisateur ;
- la résolution de l'organisation et du club courants ;
- le branding dynamique de la plateforme et du tenant actif.

Les fonctions sont volontairement séparées afin de faciliter les tests,
la maintenance et l'évolution vers une architecture multi-tenant complète.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

from .permissions import PERMISSIONS, user_has_club_permission


Context = dict[str, Any]


def _build_short_name(value: str, *, max_words: int = 3) -> str:
    """Construit un sigle lisible à partir d'un nom.

    Exemples :
        "Running Club Croisicais" -> "RCC"
        "Association Sportive" -> "AS"

    Si le nom ne contient qu'un seul mot, ses trois premiers caractères sont
    utilisés. Une chaîne vide retourne une chaîne vide.
    """

    cleaned_value = " ".join((value or "").split())
    if not cleaned_value:
        return ""

    words = cleaned_value.split()
    if len(words) == 1:
        return words[0][:3].upper()

    return "".join(word[0] for word in words[:max_words]).upper()


def _resolve_current_tenant(request: HttpRequest) -> tuple[Any | None, Any | None]:
    """Retourne l'organisation et le club actifs pour la requête.

    Le middleware peut exposer directement ``request.organization`` et
    ``request.club``. Pour assurer la compatibilité avec l'architecture
    existante, le club est aussi recherché via ``organization.legacy_club``.
    """

    organization = getattr(request, "organization", None)
    club = getattr(request, "club", None)

    if club is None and organization is not None:
        club = getattr(organization, "legacy_club", None)

    return organization, club


def permissions_context(request: HttpRequest) -> Context:
    """Expose les permissions fonctionnelles disponibles dans les templates."""

    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"can_club": {}}

    return {
        "can_club": {
            code: user_has_club_permission(user, code)
            for code in PERMISSIONS
        }
    }


def tenant_context(request: HttpRequest) -> Context:
    """Expose le tenant courant aux templates."""

    organization, club = _resolve_current_tenant(request)

    return {
        "current_organization": organization,
        "current_club": club,
    }


def branding_context(request: HttpRequest) -> Context:
    """Expose une identité visuelle dynamique et neutre.

    Priorité d'affichage :

    1. club actif ;
    2. organisation active ;
    3. identité globale de la plateforme.
    """

    organization, club = _resolve_current_tenant(request)

    platform_name = getattr(
        settings,
        "PLATFORM_NAME",
        "Plateforme associative",
    )
    platform_short_name = getattr(
        settings,
        "PLATFORM_SHORT_NAME",
        _build_short_name(platform_name),
    )
    platform_tagline = getattr(
        settings,
        "PLATFORM_TAGLINE",
        "Gestion des clubs et associations",
    )
    platform_version = getattr(settings, "PLATFORM_VERSION", "")

    brand_name = platform_name
    brand_short_name = platform_short_name
    brand_tagline = platform_tagline
    brand_logo_url = ""

    if organization is not None:
        organization_name = (
            getattr(organization, "display_name", "")
            or getattr(organization, "name", "")
        )
        organization_short_name = (
            getattr(organization, "short_name", "")
            or _build_short_name(organization_name)
        )

        brand_name = organization_name or brand_name
        brand_short_name = organization_short_name or brand_short_name
        brand_tagline = (
            getattr(organization, "tagline", "")
            or brand_tagline
        )

        organization_logo = getattr(organization, "logo", None)
        if organization_logo:
            try:
                brand_logo_url = organization_logo.url
            except (AttributeError, ValueError):
                brand_logo_url = ""

    if club is not None:
        club_name = (
            getattr(club, "nom_affichage", "")
            or getattr(club, "nom", "")
            or getattr(club, "name", "")
        )
        club_short_name = (
            getattr(club, "sigle", "")
            or getattr(club, "short_name", "")
            or _build_short_name(club_name)
        )

        brand_name = club_name or brand_name
        brand_short_name = club_short_name or brand_short_name

        club_tagline = getattr(club, "tagline", "")
        if club_tagline:
            brand_tagline = club_tagline

        club_logo = getattr(club, "logo", None)
        if club_logo:
            try:
                brand_logo_url = club_logo.url
            except (AttributeError, ValueError):
                pass

    return {
        "platform_name": platform_name,
        "platform_short_name": platform_short_name,
        "platform_tagline": platform_tagline,
        "platform_version": platform_version,
        "brand_name": brand_name,
        "brand_short_name": brand_short_name,
        "brand_tagline": brand_tagline,
        "brand_logo_url": brand_logo_url,
    }


def permissions_menu(request: HttpRequest) -> Context:
    """Context processor de compatibilité.

    Cette fonction conserve l'ancien chemin configuré dans ``settings.py`` :
    ``club.context_processors.permissions_menu``.

    Elle agrège les trois contextes afin que l'application continue de
    fonctionner sans modification immédiate de la configuration Django.
    """

    return {
        **permissions_context(request),
        **tenant_context(request),
        **branding_context(request),
    }