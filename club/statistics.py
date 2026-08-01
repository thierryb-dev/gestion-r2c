"""Calculs statistiques de l'application ``club``.

Ce module centralise les filtres statistiques et privilégie les agrégations SQL
afin d'éviter les requêtes répétées par adhérent ou par activité.

Les structures retournées restent compatibles avec les vues et les templates
historiques de l'application.
"""

from __future__ import annotations

from statistics import median
from typing import Any

from django.db.models import Count, Q, QuerySet, Sum
from django.db.models.functions import Coalesce

from .models import Activite, Adherent, Presence, Seance


STATUT_PRESENT = "present"
STATUT_EXCUSE = "excuse"
STATUT_ABSENT = "absent"
STATUT_NON_CONCERNE = "non_concerne"

STATUTS_ADHERENT_ACTIFS = ("actif", "invite")
STATUTS_ADHESION_ACTIFS = ("actif", "invite")

SEUIL_SCORE_ALERTE = 30
SEUIL_SCORE_FAIBLE = 50
NB_SEANCES_RECENTES = 20


def _arrondir(valeur: Any) -> float:
    """Convertit et arrondit une valeur numérique à deux décimales."""

    if valeur is None:
        return 0
    return round(float(valeur), 2)


def _filtres_seances(
    *,
    club=None,
    saison=None,
    activite=None,
    coach=None,
    date_debut=None,
    date_fin=None,
    prefixe: str = "",
) -> Q:
    """Construit les filtres communs applicables aux séances.

    ``prefixe`` permet de réutiliser ces filtres depuis le modèle ``Presence``
    avec le préfixe ``seance__``.
    """

    filtres = Q()

    if club is not None:
        filtres &= Q(**{f"{prefixe}club": club})
    if saison is not None:
        filtres &= Q(**{f"{prefixe}saison": saison})
    if activite is not None:
        filtres &= Q(**{f"{prefixe}activite": activite})
    if coach is not None:
        filtres &= Q(**{f"{prefixe}coachs": coach})
    if date_debut is not None:
        filtres &= Q(**{f"{prefixe}date__gte": date_debut})
    if date_fin is not None:
        filtres &= Q(**{f"{prefixe}date__lte": date_fin})

    return filtres


def _base_seances(
    club=None,
    saison=None,
    activite=None,
    coach=None,
    date_debut=None,
    date_fin=None,
) -> QuerySet:
    """Retourne les séances non annulées correspondant aux filtres."""

    return (
        Seance.objects
        .select_related("club", "saison", "activite")
        .prefetch_related("coachs")
        .filter(annulee=False)
        .filter(
            _filtres_seances(
                club=club,
                saison=saison,
                activite=activite,
                coach=coach,
                date_debut=date_debut,
                date_fin=date_fin,
            )
        )
        .distinct()
    )


def _base_seances_annulees(
    club=None,
    saison=None,
    activite=None,
    coach=None,
    date_debut=None,
    date_fin=None,
) -> QuerySet:
    """Retourne les séances annulées correspondant aux filtres."""

    return (
        Seance.objects
        .filter(annulee=True)
        .filter(
            _filtres_seances(
                club=club,
                saison=saison,
                activite=activite,
                coach=coach,
                date_debut=date_debut,
                date_fin=date_fin,
            )
        )
        .distinct()
    )


def _base_presences(
    club=None,
    saison=None,
    activite=None,
    coach=None,
    adherent=None,
    date_debut=None,
    date_fin=None,
) -> QuerySet:
    """Retourne les présences prises en compte dans les statistiques."""

    queryset = (
        Presence.objects
        .select_related(
            "seance",
            "adherent",
            "seance__activite",
            "seance__saison",
            "seance__club",
        )
        .filter(seance__annulee=False)
        .exclude(statut=STATUT_NON_CONCERNE)
        .filter(
            _filtres_seances(
                club=club,
                saison=saison,
                activite=activite,
                coach=coach,
                date_debut=date_debut,
                date_fin=date_fin,
                prefixe="seance__",
            )
        )
    )

    if adherent is not None:
        queryset = queryset.filter(adherent=adherent)

    return queryset.distinct()


def _agregations_presences(prefixe: str = "") -> dict[str, Count]:
    """Définit les agrégations SQL communes aux blocs de présence."""

    statut = f"{prefixe}statut"
    identifiant = f"{prefixe}pk"

    return {
        "total": Count(identifiant, distinct=True),
        "presents": Count(
            identifiant,
            filter=Q(**{statut: STATUT_PRESENT}),
            distinct=True,
        ),
        "excuses": Count(
            identifiant,
            filter=Q(**{statut: STATUT_EXCUSE}),
            distinct=True,
        ),
        "absents": Count(
            identifiant,
            filter=Q(**{statut: STATUT_ABSENT}),
            distinct=True,
        ),
    }


def _normaliser_bloc_presences(
    *,
    total: int = 0,
    presents: int = 0,
    excuses: int = 0,
    absents: int = 0,
) -> dict[str, int | float]:
    """Construit le dictionnaire statistique historique à partir de compteurs."""

    total = int(total or 0)
    presents = int(presents or 0)
    excuses = int(excuses or 0)
    absents = int(absents or 0)

    score_points = presents + (excuses * 0.5)

    return {
        "total": total,
        "presents": presents,
        "excuses": excuses,
        "absents": absents,
        "non_concernes": 0,
        # Compatibilité avec les anciennes vues et les tests.
        "score": score_points,
        "score_points": score_points,
        "taux_presence": _arrondir((presents / total) * 100) if total else 0,
        "taux_presence_elargi": (
            _arrondir(((presents + excuses) / total) * 100)
            if total
            else 0
        ),
        "score_moyen": (
            _arrondir((score_points / total) * 100)
            if total
            else 0
        ),
    }


def calculer_bloc_presences(queryset: QuerySet) -> dict[str, int | float]:
    """Calcule un bloc de présence en une seule requête SQL."""

    agregats = queryset.aggregate(**_agregations_presences())
    return _normaliser_bloc_presences(**agregats)


def statistiques_individuelles(
    adherent,
    saison=None,
    activite=None,
    coach=None,
    date_debut=None,
    date_fin=None,
) -> dict[str, int | float]:
    """Retourne les statistiques d'un adhérent."""

    presences = _base_presences(
        club=adherent.club,
        saison=saison,
        activite=activite,
        coach=coach,
        adherent=adherent,
        date_debut=date_debut,
        date_fin=date_fin,
    )
    return calculer_bloc_presences(presences)


def _queryset_adherents(
    *,
    club=None,
    saison=None,
    activite=None,
) -> QuerySet:
    """Retourne les adhérents éligibles à la sélection statistique."""

    queryset = (
        Adherent.objects
        .filter(statut__in=STATUTS_ADHERENT_ACTIFS)
        .select_related("club")
        .order_by("nom", "prenom", "email")
    )

    if club is not None:
        queryset = queryset.filter(club=club)

    if saison is not None:
        queryset = queryset.filter(
            adhesions_saison__saison=saison,
            adhesions_saison__statut__in=STATUTS_ADHESION_ACTIFS,
        )

    if activite is not None:
        queryset = queryset.filter(
            inscriptions_activites__activite=activite,
        )

    return queryset.distinct()


def _statistiques_par_adherent(
    presences: QuerySet,
) -> dict[int, dict[str, int | float]]:
    """Agrège toutes les présences par adhérent en une seule requête."""

    lignes = (
        presences
        .values("adherent_id")
        .annotate(**_agregations_presences())
        .order_by()
    )

    return {
        ligne["adherent_id"]: _normaliser_bloc_presences(
            total=ligne["total"],
            presents=ligne["presents"],
            excuses=ligne["excuses"],
            absents=ligne["absents"],
        )
        for ligne in lignes
    }


def _statistiques_par_activite(
    *,
    presences: QuerySet,
    seances: QuerySet,
    club=None,
    activite=None,
) -> list[dict[str, Any]]:
    """Construit les statistiques par activité avec des requêtes groupées."""

    activites = Activite.objects.filter(active=True)

    if club is not None:
        activites = activites.filter(club=club)

    if activite is not None:
        activites = activites.filter(pk=activite.pk)

    activites = activites.order_by("nom")

    stats_presences = {
        ligne["seance__activite_id"]: _normaliser_bloc_presences(
            total=ligne["total"],
            presents=ligne["presents"],
            excuses=ligne["excuses"],
            absents=ligne["absents"],
        )
        for ligne in (
            presences
            .values("seance__activite_id")
            .annotate(**_agregations_presences())
            .order_by()
        )
    }

    nombres_seances = {
        ligne["activite_id"]: ligne["nb_seances"]
        for ligne in (
            seances
            .values("activite_id")
            .annotate(nb_seances=Count("pk", distinct=True))
            .order_by()
        )
    }

    resultat = []
    for objet_activite in activites:
        stats = stats_presences.get(
            objet_activite.pk,
            _normaliser_bloc_presences(),
        )
        nb_seances = int(nombres_seances.get(objet_activite.pk, 0))

        if stats["total"] or nb_seances:
            resultat.append(
                {
                    "activite": objet_activite,
                    "nb_seances": nb_seances,
                    **stats,
                }
            )

    return resultat


def _correspond_niveau(score_moyen: float, niveau: str | None) -> bool:
    """Indique si un score correspond au filtre de niveau demandé."""

    if niveau == "alerte":
        return score_moyen < SEUIL_SCORE_ALERTE

    if niveau == "faible":
        return score_moyen < SEUIL_SCORE_FAIBLE

    return True


def statistiques_collectives(
    club=None,
    saison=None,
    activite=None,
    coach=None,
    date_debut=None,
    date_fin=None,
    niveau=None,
) -> dict[str, Any]:
    """Calcule les statistiques collectives avec un nombre borné de requêtes.

    Contrairement à l'ancienne implémentation, cette fonction ne lance pas une
    requête complète pour chaque adhérent ni pour chaque activité.
    """

    seances = _base_seances(
        club=club,
        saison=saison,
        activite=activite,
        coach=coach,
        date_debut=date_debut,
        date_fin=date_fin,
    )
    presences = _base_presences(
        club=club,
        saison=saison,
        activite=activite,
        coach=coach,
        date_debut=date_debut,
        date_fin=date_fin,
    )

    kpis = calculer_bloc_presences(presences)

    statistiques_adherents = _statistiques_par_adherent(presences)
    adherents_queryset = _queryset_adherents(
        club=club,
        saison=saison,
        activite=activite,
    )
    adherents = list(adherents_queryset)

    lignes_adherents = []
    scores = []

    for adherent in adherents:
        stats = statistiques_adherents.get(
            adherent.pk,
            _normaliser_bloc_presences(),
        )

        if stats["total"]:
            scores.append(stats["score_moyen"])

        if not _correspond_niveau(stats["score_moyen"], niveau):
            continue

        lignes_adherents.append(
            {
                "adherent": adherent,
                **stats,
            }
        )

    lignes_activites = _statistiques_par_activite(
        presences=presences,
        seances=seances,
        club=club,
        activite=activite,
    )

    kpis.update(
        {
            "nb_seances": seances.count(),
            "nb_seances_annulees_exclues": _base_seances_annulees(
                club=club,
                saison=saison,
                activite=activite,
                coach=coach,
                date_debut=date_debut,
                date_fin=date_fin,
            ).count(),
            "nb_adherents_avec_pointage": presences.aggregate(
                valeur=Count("adherent_id", distinct=True)
            )["valeur"],
            "moyenne_scores_adherents": (
                _arrondir(sum(scores) / len(scores))
                if scores
                else 0
            ),
            "mediane_scores_adherents": (
                _arrondir(median(scores))
                if scores
                else 0
            ),
            "minimum_score_adherent": min(scores) if scores else 0,
            "maximum_score_adherent": max(scores) if scores else 0,
            "nb_adherents_selection": len(adherents),
        }
    )

    seances_recentes = seances.order_by(
        "-date",
        "-heure_debut",
    )[:NB_SEANCES_RECENTES]

    return {
        "kpis": kpis,
        # Compatibilité avec les anciens templates.
        "lignes": lignes_adherents,
        "adherents": lignes_adherents,
        "activites": lignes_activites,
        "seances": seances_recentes,
        "moyenne": kpis["moyenne_scores_adherents"],
        "mediane": kpis["mediane_scores_adherents"],
        "minimum": kpis["minimum_score_adherent"],
        "maximum": kpis["maximum_score_adherent"],
        "nb_adherents": kpis["nb_adherents_selection"],
    }