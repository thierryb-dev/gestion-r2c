from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from club.models import Club
from organizations.models import Organization, OrganizationMembership


User = get_user_model()


@dataclass(frozen=True)
class BootstrapResult:
    organization: Organization
    club: Club
    membership: OrganizationMembership


def plateforme_initialisee() -> bool:
    """Indique si au moins une organisation existe déjà."""
    return Organization.objects.exists()


def verifier_utilisateur_bootstrap(user) -> None:
    """Vérifie que l'utilisateur peut initialiser la plateforme."""
    if not user or not user.is_authenticated:
        raise PermissionDenied(
            "Vous devez être authentifié pour initialiser la plateforme."
        )

    if not user.is_superuser:
        raise PermissionDenied(
            "Seul un superutilisateur peut initialiser la plateforme."
        )


@transaction.atomic
def initialiser_plateforme(
    *,
    user,
    organization_form,
    club_form,
) -> BootstrapResult:
    """
    Crée atomiquement la première organisation, son club et son propriétaire.

    Si une étape échoue, aucune donnée n'est conservée.
    """
    verifier_utilisateur_bootstrap(user)

    if plateforme_initialisee():
        raise ValidationError(
            "La plateforme est déjà initialisée."
        )

    if not organization_form.is_valid():
        raise ValidationError(
            "Le formulaire de l'organisation contient des erreurs."
        )

    organization = organization_form.save(commit=False)
    organization.is_active = True
    organization.save()

    if not club_form.is_valid():
        raise ValidationError(
            "Le formulaire du club contient des erreurs."
        )

    club = club_form.save(commit=False)
    club.organization = organization
    club.actif = True
    club.save()

    membership, created = OrganizationMembership.objects.get_or_create(
        organization=organization,
        user=user,
        defaults={
            "role": OrganizationMembership.Role.OWNER,
            "is_active": True,
        },
    )

    if not created:
        membership.role = OrganizationMembership.Role.OWNER
        membership.is_active = True
        membership.save(
            update_fields=[
                "role",
                "is_active",
            ]
        )

    return BootstrapResult(
        organization=organization,
        club=club,
        membership=membership,
    )