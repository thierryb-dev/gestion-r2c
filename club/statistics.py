from statistics import median
from django.db.models import Count, Q
from .models import Activite, Adherent, AdhesionSaison, Presence, Seance


STATUT_POIDS = {
    'present': 1.0,
    'excuse': 0.5,
    'absent': 0.0,
}


def _arrondir(valeur):
    return round(float(valeur), 2) if valeur is not None else 0


def _base_seances(club=None, saison=None, activite=None, coach=None, date_debut=None, date_fin=None):
    qs = Seance.objects.select_related('club', 'saison', 'activite').prefetch_related('coachs').filter(annulee=False)
    if club:
        qs = qs.filter(club=club)
    if saison:
        qs = qs.filter(saison=saison)
    if activite:
        qs = qs.filter(activite=activite)
    if coach:
        qs = qs.filter(coachs=coach)
    if date_debut:
        qs = qs.filter(date__gte=date_debut)
    if date_fin:
        qs = qs.filter(date__lte=date_fin)
    return qs.distinct()


def _base_presences(club=None, saison=None, activite=None, coach=None, adherent=None, date_debut=None, date_fin=None):
    qs = (
        Presence.objects
        .select_related('seance', 'adherent', 'seance__activite', 'seance__saison', 'seance__club')
        .filter(seance__annulee=False)
        .exclude(statut='non_concerne')
    )
    if club:
        qs = qs.filter(seance__club=club)
    if saison:
        qs = qs.filter(seance__saison=saison)
    if activite:
        qs = qs.filter(seance__activite=activite)
    if coach:
        qs = qs.filter(seance__coachs=coach)
    if adherent:
        qs = qs.filter(adherent=adherent)
    if date_debut:
        qs = qs.filter(seance__date__gte=date_debut)
    if date_fin:
        qs = qs.filter(seance__date__lte=date_fin)
    return qs.distinct()


def calculer_bloc_presences(qs):
    total = qs.count()
    presents = qs.filter(statut='present').count()
    excuses = qs.filter(statut='excuse').count()
    absents = qs.filter(statut='absent').count()
    score_points = presents + (excuses * 0.5)
    taux_presence = _arrondir((presents / total) * 100) if total else 0
    taux_presence_elargi = _arrondir(((presents + excuses) / total) * 100) if total else 0
    score_moyen = _arrondir((score_points / total) * 100) if total else 0
    return {
        'total': total,
        'presents': presents,
        'excuses': excuses,
        'absents': absents,
        'non_concernes': 0,
        # Compatibilité avec les tests et anciennes vues : score = points bruts.
        'score': score_points,
        'score_points': score_points,
        'taux_presence': taux_presence,
        'taux_presence_elargi': taux_presence_elargi,
        'score_moyen': score_moyen,
    }


def statistiques_individuelles(adherent, saison=None, activite=None, coach=None, date_debut=None, date_fin=None):
    qs = _base_presences(
        club=adherent.club,
        saison=saison,
        activite=activite,
        coach=coach,
        adherent=adherent,
        date_debut=date_debut,
        date_fin=date_fin,
    )
    return calculer_bloc_presences(qs)


def statistiques_collectives(club=None, saison=None, activite=None, coach=None, date_debut=None, date_fin=None, niveau=None):
    seances = _base_seances(club=club, saison=saison, activite=activite, coach=coach, date_debut=date_debut, date_fin=date_fin)
    presences = _base_presences(club=club, saison=saison, activite=activite, coach=coach, date_debut=date_debut, date_fin=date_fin)

    kpis = calculer_bloc_presences(presences)
    annulees = Seance.objects.filter(annulee=True)
    if club:
        annulees = annulees.filter(club=club)
    if saison:
        annulees = annulees.filter(saison=saison)
    if activite:
        annulees = annulees.filter(activite=activite)
    if coach:
        annulees = annulees.filter(coachs=coach)
    if date_debut:
        annulees = annulees.filter(date__gte=date_debut)
    if date_fin:
        annulees = annulees.filter(date__lte=date_fin)

    kpis.update({
        'nb_seances': seances.count(),
        'nb_seances_annulees_exclues': annulees.distinct().count(),
        'nb_adherents_avec_pointage': presences.values('adherent').distinct().count(),
    })

    adherents = Adherent.objects.filter(statut__in=['actif', 'invite']).order_by('nom', 'prenom', 'email')
    if club:
        adherents = adherents.filter(club=club)
    if saison:
        adherents = adherents.filter(adhesions_saison__saison=saison, adhesions_saison__statut__in=['actif', 'invite']).distinct()
    if activite:
        adherents = adherents.filter(inscriptions_activites__activite=activite).distinct()

    lignes_adherents = []
    scores = []
    for adherent in adherents:
        stats = statistiques_individuelles(adherent, saison=saison, activite=activite, coach=coach, date_debut=date_debut, date_fin=date_fin)
        if stats['total']:
            scores.append(stats['score_moyen'])
        if niveau == 'alerte' and stats['score_moyen'] >= 30:
            continue
        if niveau == 'faible' and stats['score_moyen'] >= 50:
            continue
        lignes_adherents.append({'adherent': adherent, **stats})

    activites = Activite.objects.filter(active=True).order_by('nom')
    if activite:
        activites = activites.filter(pk=activite.pk)
    lignes_activites = []
    for act in activites:
        stats = calculer_bloc_presences(_base_presences(club=club, saison=saison, activite=act, coach=coach, date_debut=date_debut, date_fin=date_fin))
        nb_seances = _base_seances(club=club, saison=saison, activite=act, coach=coach, date_debut=date_debut, date_fin=date_fin).count()
        if stats['total'] or nb_seances:
            lignes_activites.append({'activite': act, 'nb_seances': nb_seances, **stats})

    kpis['moyenne_scores_adherents'] = _arrondir(sum(scores) / len(scores)) if scores else 0
    kpis['mediane_scores_adherents'] = _arrondir(median(scores)) if scores else 0
    kpis['minimum_score_adherent'] = min(scores) if scores else 0
    kpis['maximum_score_adherent'] = max(scores) if scores else 0
    kpis['nb_adherents_selection'] = adherents.count()

    return {
        'kpis': kpis,
        'lignes': lignes_adherents,  # compatibilité anciens templates
        'adherents': lignes_adherents,
        'activites': lignes_activites,
        'seances': seances.order_by('-date', '-heure_debut')[:20],
        'moyenne': kpis['moyenne_scores_adherents'],
        'mediane': kpis['mediane_scores_adherents'],
        'minimum': kpis['minimum_score_adherent'],
        'maximum': kpis['maximum_score_adherent'],
        'nb_adherents': kpis['nb_adherents_selection'],
    }
