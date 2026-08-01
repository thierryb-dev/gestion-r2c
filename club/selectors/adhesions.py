"""Requêtes de lecture pour les adhésions.

Ces fonctions sont volontairement additives. Elles peuvent être adoptées vue par vue
sans modifier l'API publique actuelle de l'application.
"""

from __future__ import annotations

from django.db.models import QuerySet

from club.models import AdhesionSaison, Club, SaisonSportive


def adhesions_pour_saison(*, club: Club, saison: SaisonSportive) -> QuerySet[AdhesionSaison]:
    if saison.club_id != club.pk:
        return AdhesionSaison.objects.none()
    return (
        AdhesionSaison.objects
        .filter(saison=saison, saison__club=club)
        .select_related("adherent", "saison")
        .order_by("adherent__nom", "adherent__prenom")
    )


def adhesions_actives_pour_saison(*, club: Club, saison: SaisonSportive) -> QuerySet[AdhesionSaison]:
    return adhesions_pour_saison(club=club, saison=saison).filter(
        statut__in=("actif", "invite")
    )
