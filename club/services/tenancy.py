"""Garde-fous multi-association réutilisables."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied

from club.models import Club


def club_depuis_request(request) -> Club:
    organization = getattr(request, "organization", None)
    club = getattr(organization, "legacy_club", None) if organization else None
    if club is None:
        raise PermissionDenied("Aucune association n'est liée à cette organisation.")
    return club


def verifier_appartenance_club(*, objet, club: Club, attribut: str = "club_id"):
    valeur = getattr(objet, attribut, None)
    if valeur != club.pk:
        raise PermissionDenied("Cette donnée n'appartient pas à l'association active.")
    return objet
