"""Services métier pour préparer une nouvelle saison.

La logique reste indépendante de l'interface afin d'être réutilisable depuis
une vue web, une commande de gestion ou une future API SaaS.
"""
from dataclasses import dataclass
from datetime import date

from django.db import transaction

from club.models import Adherent, AdhesionSaison, SaisonSportive


@dataclass(frozen=True)
class LignePreparation:
    adherent: Adherent
    adhesion_source: AdhesionSaison
    adhesion_cible: AdhesionSaison | None
    decision: str
    date_proposee: date


def construire_lignes_preparation(
    saison_source: SaisonSportive,
    saison_cible: SaisonSportive,
    recherche: str = '',
):
    """Construit les lignes de renouvellement sans modifier la base."""
    adhesions_source = (
        AdhesionSaison.objects
        .filter(saison=saison_source, statut='actif')
        .select_related('adherent', 'saison')
        .order_by('adherent__nom', 'adherent__prenom')
    )
    recherche = (recherche or '').strip()
    for terme in recherche.split():
        from django.db.models import Q
        adhesions_source = adhesions_source.filter(
            Q(adherent__nom__icontains=terme)
            | Q(adherent__prenom__icontains=terme)
            | Q(adherent__email__icontains=terme)
            | Q(adherent__telephone__icontains=terme)
        )

    existantes = {
        adhesion.adherent_id: adhesion
        for adhesion in AdhesionSaison.objects.filter(saison=saison_cible)
    }
    lignes = []
    for adhesion_source in adhesions_source:
        adhesion_cible = existantes.get(adhesion_source.adherent_id)
        decision = (
            'renouveler'
            if adhesion_cible and adhesion_cible.statut == 'actif'
            else 'non_renouveler'
        )
        lignes.append(LignePreparation(
            adherent=adhesion_source.adherent,
            adhesion_source=adhesion_source,
            adhesion_cible=adhesion_cible,
            decision=decision,
            date_proposee=(
                adhesion_cible.date_adhesion
                if adhesion_cible else saison_cible.date_debut
            ),
        ))
    return lignes


@transaction.atomic
def appliquer_preparation_saison(
    saison_source: SaisonSportive,
    saison_cible: SaisonSportive,
    renouveler_ids: set[int],
    dates: dict[int, date],
):
    """Enregistre les décisions pour tous les membres de la saison source.

    Les profils et le choix d'inclusion statistique sont recopiés. Une personne
    non cochée reçoit une ligne ``non_renouvele`` dans la saison cible, ce qui
    rend la décision explicite et auditable.
    """
    resultats = {'renouveles': 0, 'non_renouveles': 0, 'modifies': 0}
    sources = (
        AdhesionSaison.objects
        .filter(saison=saison_source, statut='actif')
        .select_related('adherent')
    )
    for source in sources:
        est_renouvele = source.adherent_id in renouveler_ids
        date_adhesion = dates.get(source.adherent_id, saison_cible.date_debut)
        if not (saison_cible.date_debut <= date_adhesion <= saison_cible.date_fin):
            date_adhesion = saison_cible.date_debut

        defaults = {
            'date_adhesion': date_adhesion,
            'date_fin': None,
            'statut': 'actif' if est_renouvele else 'non_renouvele',
            'profil': source.profil,
            'inclure_statistiques': (
                source.inclure_statistiques if est_renouvele else False
            ),
            'commentaire': (
                'Renouvellement préparé depuis '
                f'{saison_source.nom}.' if est_renouvele else
                f'Non-renouvellement constaté après {saison_source.nom}.'
            ),
        }
        _, created = AdhesionSaison.objects.update_or_create(
            adherent=source.adherent,
            saison=saison_cible,
            defaults=defaults,
        )
        if created:
            cle = 'renouveles' if est_renouvele else 'non_renouveles'
            resultats[cle] += 1
        else:
            resultats['modifies'] += 1
    return resultats
