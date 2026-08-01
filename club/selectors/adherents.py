"""Requêtes de lecture optimisées pour les adhérents."""

from __future__ import annotations

from django.db.models import Q, QuerySet

from club.models import Adherent, Club


def adherents_du_club(*, club: Club, inclure_archives: bool = False) -> QuerySet[Adherent]:
    qs = Adherent.objects.filter(club=club)
    if not inclure_archives:
        qs = qs.exclude(statut="archive")
    return qs.order_by("nom", "prenom", "email")


def rechercher_adherents(*, club: Club, recherche: str, inclure_archives: bool = False) -> QuerySet[Adherent]:
    qs = adherents_du_club(club=club, inclure_archives=inclure_archives)
    for terme in (recherche or "").strip().split():
        qs = qs.filter(
            Q(nom__icontains=terme)
            | Q(prenom__icontains=terme)
            | Q(email__icontains=terme)
            | Q(telephone__icontains=terme)
        )
    return qs.distinct()
