import csv
import io
import json
import zipfile
from datetime import date, timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import serializers
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, Min, Value, IntegerField
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    ActiviteForm, AdherentForm, AnnulationSeanceForm, ClubForm, ImportGoogleContactsUploadForm,
    AdhesionSaisonForm, AdhesionSaisonFilterForm, AdhesionGroupeSaisonChoixForm,
    InscriptionActiviteForm, InscriptionActiviteGlobalForm, InscriptionActiviteFilterForm, InscriptionGroupeActiviteChoixForm,
    FonctionConseilAdministrationForm, MembreConseilAdministrationForm, EvenementClubForm, ReponseEvenementAdminForm, ReponseEvenementPublicForm,
    CourseNatureForm, ServiceCourseNatureForm, BenevoleCourseNatureForm, BenevoleCourseNaturePublicForm,
    SaisonSportiveForm, SeanceForm, SondageSeanceForm, LieuSeanceForm, ReponseSondageSeancePublicForm, StatistiquesFilterForm, extraire_contacts_google_csv,
)
from .models import (
    Activite, Adherent, Club, AdhesionSaison, InscriptionActivite, Presence, SaisonSportive, Seance, LieuSeance,
    FonctionConseilAdministration, MembreConseilAdministration, EvenementClub, ReponseEvenement, AccompagnantEvenement,
    CourseNature, ServiceCourseNature, BenevoleCourseNature, ReponseSondageSeance,
)
from .permissions import club_permission_required
from .statistics import statistiques_collectives, statistiques_individuelles


# =============================================================================
# RECHERCHE INTELLIGENTE ET TRI ALPHABÉTIQUE
# =============================================================================

def recherche_intelligente_adherents(qs, recherche, prefix=''):
    """Recherche tolérante par mots : nom, prénom, email, téléphone.

    Exemple : "dur mar" trouve DURAND Marie. Chaque mot saisi doit être
    présent dans au moins un des champs utiles.
    """
    recherche = (recherche or '').strip()
    if not recherche:
        return qs.order_by(f'{prefix}nom', f'{prefix}prenom', f'{prefix}email')
    for terme in recherche.split():
        condition = (
            Q(**{f'{prefix}nom__icontains': terme}) |
            Q(**{f'{prefix}prenom__icontains': terme}) |
            Q(**{f'{prefix}email__icontains': terme}) |
            Q(**{f'{prefix}telephone__icontains': terme})
        )
        qs = qs.filter(condition)
    return qs.order_by(f'{prefix}nom', f'{prefix}prenom', f'{prefix}email').distinct()


def recherche_intelligente_conseil(qs, recherche):
    recherche = (recherche or '').strip()
    if not recherche:
        return qs
    for terme in recherche.split():
        qs = qs.filter(
            Q(adherent__nom__icontains=terme) |
            Q(adherent__prenom__icontains=terme) |
            Q(adherent__email__icontains=terme) |
            Q(adherent__telephone__icontains=terme) |
            Q(fonctions__nom__icontains=terme)
        )
    return qs.distinct()



def creer_reponses_sondage_manquantes(seance):
    """Prépare les jetons sécurisés pour tous les adhérents éligibles à la séance."""
    reponses = []
    with transaction.atomic():
        for adherent in seance.adherents_a_pointer():
            reponse, _ = ReponseSondageSeance.objects.get_or_create(
                seance=seance,
                adherent=adherent,
            )
            reponses.append(reponse)
    return ReponseSondageSeance.objects.filter(seance=seance).select_related('adherent').order_by('adherent__nom', 'adherent__prenom')


def lien_reponse_sondage(request, reponse):
    return request.build_absolute_uri(reverse('club:repondre_sondage_seance', args=[reponse.token]))

def get_club_actif():
    return Club.objects.filter(actif=True).order_by('nom').first()


def get_saison_active():
    return SaisonSportive.objects.filter(active=True, cloturee=False).select_related('club').first()


def construire_parcours_utilisateur():
    """Construit une liste d'étapes opérationnelles pour guider le club.

    Le but est d'éviter les impasses dans le parcours : conseil avant adhérents,
    séance avant lieux, pointage avant inscriptions, etc.
    """
    club = get_club_actif()
    saison = get_saison_active()
    has_club = Club.objects.exists()
    has_saison = SaisonSportive.objects.exists()
    has_activite = Activite.objects.filter(active=True).exists()
    has_adherent = Adherent.objects.filter(statut__in=['actif', 'invite']).exists()
    has_adhesion = AdhesionSaison.objects.filter(statut__in=['actif', 'invite']).exists()
    has_inscription = InscriptionActivite.objects.filter(active=True).exists()
    has_lieu_rdv = LieuSeance.objects.filter(actif=True, type_lieu__in=['rendez_vous', 'mixte']).exists()
    has_lieu_spot = LieuSeance.objects.filter(actif=True, type_lieu__in=['seance', 'mixte']).exists()
    has_seance = Seance.objects.exists()

    return [
        {
            'numero': 1, 'titre': 'Association',
            'ok': has_club,
            'texte': 'Renseigner la fiche association avant les autres modules.',
            'url': reverse('club:fiche_association'),
            'action': 'Ouvrir la fiche association',
        },
        {
            'numero': 2, 'titre': 'Saison sportive',
            'ok': bool(saison),
            'texte': 'Créer ou activer la saison courante avant les adhésions, le conseil et les séances.',
            'url': reverse('club:liste_saisons'),
            'action': 'Gérer les saisons',
        },
        {
            'numero': 3, 'titre': 'Activités',
            'ok': has_activite,
            'texte': 'Créer les activités proposées : marche nordique, Nordic Tonic, course à pied, etc.',
            'url': reverse('club:liste_activites'),
            'action': 'Gérer les activités',
        },
        {
            'numero': 4, 'titre': 'Adhérents',
            'ok': has_adherent,
            'texte': 'Importer les contacts ou créer les adhérents avant les adhésions et le conseil.',
            'url': reverse('club:import_google_contacts'),
            'action': 'Importer des adhérents',
        },
        {
            'numero': 5, 'titre': 'Adhésions saisonnières',
            'ok': has_adhesion,
            'texte': 'Créer les adhésions/réadhésions de la saison. Cette date pilote les activités par défaut.',
            'url': reverse('club:adhesion_groupe_saison'),
            'action': 'Renouveler les adhésions',
        },
        {
            'numero': 6, 'titre': 'Inscriptions aux activités',
            'ok': has_inscription,
            'texte': 'Inscrire les adhérents aux activités. Le pointage utilisera ces dates exactes.',
            'url': reverse('club:inscription_groupe_activite'),
            'action': 'Inscrire aux activités',
        },
        {
            'numero': 7, 'titre': 'Lieux RDV et spots',
            'ok': has_lieu_rdv and has_lieu_spot,
            'texte': 'Créer les lieux de rendez-vous et les lieux réels de séance avant de déclarer une séance.',
            'url': reverse('club:liste_lieux_seance'),
            'action': 'Gérer les lieux',
        },
        {
            'numero': 8, 'titre': 'Séances déclarées',
            'ok': has_seance,
            'texte': 'Déclarer la séance, la visualiser, puis préparer le sondage et le pointage.',
            'url': reverse('club:creer_seance'),
            'action': 'Déclarer une séance',
        },
    ]


def progression_parcours(etapes):
    total = len(etapes) or 1
    ok = sum(1 for e in etapes if e.get('ok'))
    return {'ok': ok, 'total': total, 'pourcentage': round(ok * 100 / total)}


def redirect_seance_absente(request):
    messages.warning(request, "Cette séance n'existe plus ou a été supprimée. Retour à la liste des séances déclarées.")
    return redirect('club:liste_seances')


APPLICATION_MODELS = [
    Club,
    Activite,
    SaisonSportive,
    Adherent,
    AdhesionSaison,
    InscriptionActivite,
    LieuSeance,
    Seance,
    Presence,
    ReponseSondageSeance,
    FonctionConseilAdministration,
    MembreConseilAdministration,
    EvenementClub,
    ReponseEvenement,
    AccompagnantEvenement,
    CourseNature,
    ServiceCourseNature,
    BenevoleCourseNature,
]


def supprimer_donnees_application():
    """Supprime les données métier dans un ordre compatible avec les relations."""
    AccompagnantEvenement.objects.all().delete()
    ReponseEvenement.objects.all().delete()
    BenevoleCourseNature.objects.all().delete()
    ServiceCourseNature.objects.all().delete()
    CourseNature.objects.all().delete()
    ReponseSondageSeance.objects.all().delete()
    Presence.objects.all().delete()
    Seance.objects.all().delete()
    LieuSeance.objects.all().delete()
    InscriptionActivite.objects.all().delete()
    AdhesionSaison.objects.all().delete()
    MembreConseilAdministration.objects.all().delete()
    FonctionConseilAdministration.objects.all().delete()
    EvenementClub.objects.all().delete()
    Adherent.objects.all().delete()
    Activite.objects.all().delete()
    SaisonSportive.objects.all().delete()
    Club.objects.all().delete()


@club_permission_required('dashboard')
def tableau_bord(request):
    club = get_club_actif()
    saison = get_saison_active()
    etapes = construire_parcours_utilisateur()
    return render(request, 'club/tableau_bord.html', {
        'club': club,
        'saison': saison,
        'etapes_parcours': etapes,
        'progression_parcours': progression_parcours(etapes),
        'nb_adherents': Adherent.objects.filter(statut='actif').count(),
        'nb_adherents_saison': saison.adhesions.filter(statut__in=['actif', 'invite']).values('adherent').distinct().count() if saison else 0,
        'nb_inscriptions_actives': InscriptionActivite.objects.filter(active=True).count(),
        'nb_lieux': LieuSeance.objects.filter(actif=True).count(),
        'nb_seances_a_pointer': Seance.objects.filter(annulee=False, cloturee=False).count(),
        'prochaines_seances': Seance.objects.select_related('activite','saison','club','lieu_rendez_vous_obj','lieu_seance_obj').filter(annulee=False).order_by('date')[:8],
    })


@club_permission_required('association_view')
def fiche_association(request):
    club = get_club_actif() or Club.objects.order_by('nom').first()
    return render(request, 'club/fiche_association.html', {'club': club})


@club_permission_required('association_change')
def modifier_association(request):
    club = get_club_actif() or Club.objects.order_by('nom').first()
    if not club:
        club = Club()
    form = ClubForm(request.POST or None, instance=club)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Association enregistrée.'); return redirect('club:fiche_association')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier l’association'})


@club_permission_required('activites_change')
def liste_activites(request):
    return render(request, 'club/liste_activites.html', {'activites': Activite.objects.order_by('nom')})


@club_permission_required('activites_change')
def creer_activite(request):
    form = ActiviteForm(request.POST or None, initial={'active': True})
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Activité créée.'); return redirect('club:liste_activites')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une activité'})


@club_permission_required('activites_change')
def modifier_activite(request, activite_id):
    activite = get_object_or_404(Activite, pk=activite_id)
    form = ActiviteForm(request.POST or None, instance=activite)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Activité modifiée.'); return redirect('club:liste_activites')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une activité'})


@club_permission_required('saisons_change')
def liste_saisons(request):
    saisons = SaisonSportive.objects.select_related('club').annotate(nb_adherents=Count('adhesions__adherent', filter=Q(adhesions__statut__in=['actif', 'invite']), distinct=True)).order_by('club__nom','-date_debut')
    return render(request, 'club/liste_saisons.html', {'saisons': saisons})


@club_permission_required('saisons_change')
def creer_saison(request):
    form = SaisonSportiveForm(request.POST or None, initial={'active': True, 'cloturee': False})
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Saison créée.'); return redirect('club:liste_saisons')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une saison sportive'})


@club_permission_required('saisons_change')
def modifier_saison(request, saison_id):
    saison = get_object_or_404(SaisonSportive, pk=saison_id)
    form = SaisonSportiveForm(request.POST or None, instance=saison)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Saison modifiée.'); return redirect('club:liste_saisons')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une saison sportive'})


@club_permission_required('adherents_view')
def liste_adherents(request):
    q = request.GET.get('q', '').strip()
    qs = recherche_intelligente_adherents(Adherent.objects.select_related('club'), q)
    return render(request, 'club/liste_adherents.html', {'adherents': qs, 'q': q})


@club_permission_required('adherents_change')
def creer_adherent(request):
    form = AdherentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        adherent = form.save(); messages.success(request, 'Adhérent créé.'); return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un adhérent'})


@club_permission_required('adherents_view')
def fiche_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent.objects.select_related('club'), pk=adherent_id)
    saison = get_saison_active()
    return render(request, 'club/fiche_adherent.html', {
        'adherent': adherent,
        'saison': saison,
        'stats': statistiques_individuelles(adherent, saison=saison),
        'adhesions': adherent.adhesions_saison.select_related('saison').order_by('-saison__date_debut'),
        'inscriptions': adherent.inscriptions_activites.select_related('activite','saison').order_by('-saison__date_debut','activite__nom'),
        'presences': adherent.presences.select_related('seance','seance__activite').order_by('-seance__date')[:20],
    })


@club_permission_required('adherents_change')
def modifier_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    form = AdherentForm(request.POST or None, instance=adherent)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Adhérent modifié.'); return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un adhérent'})


@club_permission_required('adherents_delete')
def supprimer_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    if request.method == 'POST':
        try:
            adherent.delete(); messages.success(request, 'Adhérent supprimé.'); return redirect('club:liste_adherents')
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else exc.messages[0])
            return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/confirmation.html', {'titre': 'Supprimer l’adhérent', 'message': f'Supprimer {adherent} ?', 'retour': reverse('club:fiche_adherent', args=[adherent.id])})


@club_permission_required('adherents_change')
def ajouter_activite_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id)
    form = InscriptionActiviteForm(request.POST or None, adherent=adherent)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Activité ajoutée à l’adhérent.'); return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': f'Ajouter une activité à {adherent}'})



@club_permission_required('seances_view')
def liste_lieux_seance(request):
    recherche = (request.GET.get('q') or '').strip()
    type_lieu = (request.GET.get('type_lieu') or '').strip()
    qs = LieuSeance.objects.all().order_by('nom', 'commune')
    if type_lieu:
        qs = qs.filter(type_lieu=type_lieu)
    if recherche:
        for terme in recherche.split():
            qs = qs.filter(
                Q(nom__icontains=terme) |
                Q(commune__icontains=terme) |
                Q(adresse__icontains=terme) |
                Q(precisions__icontains=terme)
            )
    return render(request, 'club/liste_lieux_seance.html', {
        'lieux': qs,
        'q': recherche,
        'type_lieu': type_lieu,
        'types_lieux': LieuSeance.TYPE_CHOICES,
    })


@club_permission_required('seances_change')
def creer_lieu_seance(request):
    form = LieuSeanceForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Lieu enregistré. Il est maintenant disponible dans les formulaires de séance.')
        return redirect('club:liste_lieux_seance')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un lieu'})


@club_permission_required('seances_change')
def modifier_lieu_seance(request, lieu_id):
    lieu = get_object_or_404(LieuSeance, pk=lieu_id)
    form = LieuSeanceForm(request.POST or None, instance=lieu)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Lieu modifié.')
        return redirect('club:liste_lieux_seance')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un lieu'})


@club_permission_required('seances_change')
def supprimer_lieu_seance(request, lieu_id):
    lieu = get_object_or_404(LieuSeance, pk=lieu_id)
    utilise = lieu.seances_rendez_vous.exists() or lieu.seances_spot.exists()
    if request.method == 'POST':
        if utilise:
            lieu.actif = False
            lieu.save(update_fields=['actif'])
            messages.warning(request, 'Ce lieu est utilisé par des séances : il a été désactivé au lieu d’être supprimé.')
        else:
            lieu.delete()
            messages.success(request, 'Lieu supprimé.')
        return redirect('club:liste_lieux_seance')
    message = f"Supprimer le lieu {lieu} ?"
    if utilise:
        message = f"Le lieu {lieu} est utilisé par des séances. Il sera désactivé pour préserver l’historique."
    return render(request, 'club/confirmation.html', {'titre': 'Supprimer / désactiver le lieu', 'message': message, 'retour': reverse('club:liste_lieux_seance')})


@club_permission_required('seances_view')
def liste_seances(request):
    qs = Seance.objects.select_related(
        'club','saison','activite','lieu_rendez_vous_obj','lieu_seance_obj'
    ).prefetch_related('coachs').order_by('-date', '-heure_debut')
    q = (request.GET.get('q') or '').strip()
    saison_id = request.GET.get('saison') or ''
    activite_id = request.GET.get('activite') or ''
    statut = request.GET.get('statut') or ''
    if saison_id:
        qs = qs.filter(saison_id=saison_id)
    if activite_id:
        qs = qs.filter(activite_id=activite_id)
    if statut == 'annulee':
        qs = qs.filter(annulee=True)
    elif statut == 'cloturee':
        qs = qs.filter(cloturee=True, annulee=False)
    elif statut == 'ouverte':
        qs = qs.filter(cloturee=False, annulee=False)
    if q:
        for terme in q.split():
            qs = qs.filter(
                Q(activite__nom__icontains=terme) |
                Q(lieu_rendez_vous__icontains=terme) |
                Q(lieu_seance__icontains=terme) |
                Q(lieu_rendez_vous_obj__nom__icontains=terme) |
                Q(lieu_seance_obj__nom__icontains=terme) |
                Q(coachs__nom__icontains=terme) |
                Q(coachs__prenom__icontains=terme)
            )
    return render(request, 'club/liste_seances.html', {
        'seances': qs.distinct(),
        'q': q,
        'saisons': SaisonSportive.objects.order_by('-date_debut'),
        'activites': Activite.objects.filter(active=True).order_by('nom'),
        'saison_id': str(saison_id),
        'activite_id': str(activite_id),
        'statut': statut,
    })




def preconditions_declaration_seance():
    """Vérifie que les éléments obligatoires existent avant de déclarer une séance."""
    return {
        'clubs': Club.objects.exists(),
        'saisons': SaisonSportive.objects.exists(),
        'activites': Activite.objects.filter(active=True).exists(),
        'lieux_rdv': LieuSeance.objects.filter(actif=True, type_lieu__in=['rendez_vous', 'mixte']).exists(),
        'lieux_spots': LieuSeance.objects.filter(actif=True, type_lieu__in=['seance', 'mixte']).exists(),
    }

def declaration_seance_possible(preconditions):
    return all(preconditions.values())

@club_permission_required('seances_change')
def creer_seance(request):
    preconditions = preconditions_declaration_seance()
    if not declaration_seance_possible(preconditions):
        return render(request, 'club/preconditions_seance.html', {
            'titre': 'Avant de déclarer une séance',
            'preconditions': preconditions,
        })

    form = SeanceForm(request.POST or None)
    if request.method == 'POST':
        if form.is_valid():
            with transaction.atomic():
                seance = form.save(commit=False)
                seance.save()
                form.save_m2m()
            messages.success(request, 'Séance déclarée. Vous pouvez maintenant la visualiser, la modifier, préparer le sondage ou la pointer.')
            return redirect('club:detail_seance', seance_id=seance.id)
        messages.error(request, 'La séance n’a pas été enregistrée : vérifiez les champs signalés.')
    return render(request, 'club/formulaire.html', {
        'form': form,
        'titre': 'Déclarer une séance',
        'aide_formulaire': "Sélectionnez obligatoirement le club, la saison, l’activité, le lieu de rendez-vous et le lieu réel de séance. Les listes déroulantes disposent d’une recherche rapide.",
    })


@club_permission_required('seances_view')
def detail_seance(request, seance_id):
    seance = (
        Seance.objects.select_related(
            'club', 'saison', 'activite', 'lieu_rendez_vous_obj', 'lieu_seance_obj'
        ).prefetch_related('coachs').filter(pk=seance_id).first()
    )
    if not seance:
        return redirect_seance_absente(request)
    ids_eligibles = ids_adherents_eligibles_pour_seance(seance)
    nb_presences = seance.presences.filter(adherent_id__in=ids_eligibles).count()
    return render(request, 'club/detail_seance.html', {
        'seance': seance,
        'nb_eligibles': len(ids_eligibles),
        'nb_presences': nb_presences,
    })


@club_permission_required('seances_change')
def modifier_seance(request, seance_id):
    seance = Seance.objects.prefetch_related('coachs').filter(pk=seance_id).first()
    if not seance:
        return redirect_seance_absente(request)
    form = SeanceForm(request.POST or None, instance=seance)
    if request.method == 'POST':
        if form.is_valid():
            with transaction.atomic():
                seance = form.save(commit=False)
                seance.save()
                form.save_m2m()
            messages.success(request, 'Séance modifiée : date, horaires, lieux, coachs et précisions sont enregistrés.')
            return redirect('club:modifier_seance', seance_id=seance.id)
        messages.error(request, 'La séance n’a pas été modifiée : vérifiez les champs signalés.')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une séance', 'aide_formulaire': 'La date déclarée est conservée et réaffichée au format attendu. Les lieux RDV et spot restent deux champs distincts.'})



@club_permission_required('seances_change')
def supprimer_seance(request, seance_id):
    seance = get_object_or_404(Seance.objects.select_related('activite','saison'), pk=seance_id)
    nb_presences = seance.presences.count()
    if request.method == 'POST':
        if nb_presences:
            messages.error(request, 'Suppression impossible : cette séance possède déjà des pointages. Annulez-la si elle ne doit pas compter dans les statistiques.')
            return redirect('club:liste_seances')
        seance.delete()
        messages.success(request, 'Séance supprimée.')
        return redirect('club:liste_seances')
    message = f"Supprimer définitivement la séance {seance} du {seance.date:%d/%m/%Y} ?"
    if nb_presences:
        message = "Cette séance possède déjà des pointages : elle ne peut pas être supprimée. Utilisez l’annulation pour la retirer des statistiques."
    return render(request, 'club/confirmation.html', {
        'titre': 'Supprimer une séance',
        'message': message,
        'retour': reverse('club:liste_seances'),
    })


@club_permission_required('seances_cancel')
def annuler_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    form = AnnulationSeanceForm(request.POST or None, instance=seance)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False); obj.annulee = True; obj.save(); messages.success(request, 'Séance annulée.'); return redirect('club:liste_seances')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Annuler une séance'})


@club_permission_required('seances_close')
def cloturer_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id)
    if request.method == 'POST':
        seance.cloturee = True; seance.save(); messages.success(request, 'Séance clôturée.'); return redirect('club:liste_pointage')
    return render(request, 'club/confirmation.html', {'titre': 'Clôturer la séance', 'message': f'Clôturer {seance} ?', 'retour': reverse('club:liste_pointage')})


def rediriger_pointage(request, seance_id):
    return redirect('club:pointer_seance', seance_id)


def ids_adherents_eligibles_pour_seance(seance):
    """Retourne les IDs des adhérents réellement éligibles au pointage.

    Règle métier : un adhérent ne doit apparaître au pointage que si son
    inscription à l'activité est active à la date exacte de la séance.
    Une inscription qui commence après la séance, ou qui s'est terminée avant,
    exclut automatiquement l'adhérent du pointage.
    """
    return list(seance.adherents_a_pointer().values_list('id', flat=True))


def nettoyer_presences_non_eligibles(seance, ids_eligibles):
    """Supprime les présences créées par erreur pour des adhérents non éligibles.

    Cette correction évite qu'un adhérent dont l'adhésion à l'activité commence
    après la date de séance reste visible ou comptabilisé au pointage.
    Les séances annulées ou clôturées ne sont pas modifiées ici.
    """
    if seance.annulee or seance.cloturee:
        return 0
    qs = Presence.objects.filter(seance=seance).exclude(adherent_id__in=ids_eligibles)
    nb = qs.count()
    if nb:
        qs.delete()
    return nb


@club_permission_required('sondages_view')
def liste_sondages(request):
    qs = (
        Seance.objects
        .select_related('club','saison','activite')
        .prefetch_related('coachs')
        .filter(annulee=False)
        .order_by('-date', '-heure_debut')
    )
    return render(request, 'club/liste_sondages.html', {'seances': qs})


@club_permission_required('sondages_change')
def preparer_sondage_seance(request, seance_id):
    seance = get_object_or_404(
        Seance.objects.select_related('club','saison','activite').prefetch_related('coachs'),
        pk=seance_id,
    )
    form = SondageSeanceForm(request.POST or None, instance=seance)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Informations de sondage enregistrées. Les liens de réponse sont prêts.')
        return redirect('club:preparer_sondage_seance', seance.id)

    reponses = creer_reponses_sondage_manquantes(seance)
    liens_reponses = [(r, lien_reponse_sondage(request, r)) for r in reponses]
    return render(request, 'club/preparer_sondage_seance.html', {
        'seance': seance,
        'form': form,
        'message_whatsapp': seance.message_whatsapp_sondage(),
        'liens_reponses': liens_reponses,
        'nb_oui': reponses.filter(reponse='oui').count(),
        'nb_non': reponses.filter(reponse='non').count(),
        'nb_sans_reponse': reponses.filter(reponse='en_attente').count(),
    })


def repondre_sondage_seance(request, token):
    reponse = get_object_or_404(
        ReponseSondageSeance.objects.select_related('seance', 'seance__activite', 'adherent'),
        token=token,
    )
    seance = reponse.seance
    if seance.annulee:
        return render(request, 'club/reponse_sondage_indisponible.html', {'titre': 'Séance annulée', 'message': 'Cette séance a été annulée.'})
    if seance.cloturee:
        return render(request, 'club/reponse_sondage_indisponible.html', {'titre': 'Séance clôturée', 'message': 'Le pointage de cette séance est clôturé.'})

    form = ReponseSondageSeancePublicForm(request.POST or None, instance=reponse)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return render(request, 'club/reponse_sondage_ok.html', {'reponse': reponse})
    return render(request, 'club/repondre_sondage_seance.html', {'form': form, 'reponse': reponse, 'seance': seance})


@club_permission_required('pointage')
def liste_pointage(request):
    qs = Seance.objects.select_related('club','saison','activite').prefetch_related('coachs').filter(annulee=False).order_by('-date')
    return render(request, 'club/liste_pointage.html', {'seances': qs})


@club_permission_required('pointage')
def pointer_seance(request, seance_id):
    seance = (
        Seance.objects.select_related(
            'club', 'saison', 'activite', 'lieu_rendez_vous_obj', 'lieu_seance_obj'
        ).filter(pk=seance_id).first()
    )
    if not seance:
        return redirect_seance_absente(request)
    if seance.annulee or seance.cloturee:
        messages.error(request, 'Cette séance ne peut plus être pointée.')
        return redirect('club:liste_pointage')

    ids_eligibles = ids_adherents_eligibles_pour_seance(seance)
    with transaction.atomic():
        nb_nettoyes = nettoyer_presences_non_eligibles(seance, ids_eligibles)
        for adherent in seance.adherents_a_pointer():
            reponse = ReponseSondageSeance.objects.filter(seance=seance, adherent=adherent).first()
            if reponse and reponse.reponse == 'oui':
                defaults = {'statut': 'present', 'commentaire': 'Prérempli depuis réponse sondage : Oui'}
            elif reponse and reponse.reponse == 'non':
                defaults = {'statut': 'excuse', 'commentaire': 'Prérempli depuis réponse sondage : Non'}
            else:
                defaults = {'statut': 'absent', 'commentaire': 'Sans réponse au sondage - à vérifier'}
            Presence.objects.get_or_create(seance=seance, adherent=adherent, defaults=defaults)
    if nb_nettoyes:
        messages.warning(request, f'{nb_nettoyes} présence(s) non éligible(s) ont été retirée(s) du pointage.')

    presences = (
        seance.presences
        .select_related('adherent')
        .filter(adherent_id__in=ids_eligibles)
        .order_by('adherent__nom', 'adherent__prenom')
    )
    reponses_sondage = (
        ReponseSondageSeance.objects
        .filter(seance=seance, adherent_id__in=ids_eligibles)
        .select_related('adherent')
        .order_by('adherent__nom', 'adherent__prenom')
    )
    if request.method == 'POST':
        for p in presences:
            statut = request.POST.get(f'statut_{p.id}')
            if statut in dict(Presence.STATUT_CHOICES):
                p.statut = statut
                p.commentaire = request.POST.get(f'commentaire_{p.id}', '')[:255]
                p.save()
        messages.success(request, 'Pointage enregistré.')
        return redirect('club:pointer_seance', seance.id)

    return render(request, 'club/pointage_seance.html', {
        'seance': seance,
        'presences': presences,
        'reponses_sondage': reponses_sondage,
        'nb_eligibles': len(ids_eligibles),
    })


@club_permission_required('stats_view')
def statistiques(request):
    form = StatistiquesFilterForm(request.GET or None)
    data = {}
    if form.is_valid():
        saison = form.cleaned_data.get('saison')
        data = statistiques_collectives(
            club=saison.club if saison else get_club_actif(),
            saison=saison,
            activite=form.cleaned_data.get('activite'),
            coach=form.cleaned_data.get('coach'),
            date_debut=form.cleaned_data.get('date_debut'),
            date_fin=form.cleaned_data.get('date_fin'),
            niveau=form.cleaned_data.get('niveau'),
        )
    return render(request, 'club/statistiques.html', {'form': form, 'stats': data})


@club_permission_required('relances_view')
def relances(request):
    club = get_club_actif()
    seuil = club.seuil_absence_jours if club else 45
    limite = timezone.localdate() - timedelta(days=seuil)
    adherents = []
    for a in recherche_intelligente_adherents(Adherent.objects.filter(statut='actif'), request.GET.get('q', '')):
        derniere = a.presences.filter(statut='present', seance__annulee=False).order_by('-seance__date').first()
        if not derniere or derniere.seance.date < limite:
            adherents.append({'adherent': a, 'derniere': derniere})
    return render(request, 'club/relances.html', {'lignes': adherents, 'seuil': seuil, 'q': request.GET.get('q', '')})


@club_permission_required('import_contacts')
def import_google_contacts(request):
    if request.method == 'POST' and request.POST.get('phase') == 'preview':
        form = ImportGoogleContactsUploadForm(request.POST, request.FILES)
        if form.is_valid():
            club = form.cleaned_data['club']
            rows = extraire_contacts_google_csv(form.cleaned_data['fichier'], club)
            request.session['import_contacts_rows'] = rows
            request.session['import_contacts_club_id'] = club.id
            request.session['import_contacts_statut'] = form.cleaned_data['statut']
            return render(request, 'club/import_google_contacts_preview.html', {'rows': rows, 'club': club})
    elif request.method == 'POST' and request.POST.get('phase') == 'confirm':
        rows = request.session.get('import_contacts_rows', [])
        club_id = request.session.get('import_contacts_club_id')
        statut = request.session.get('import_contacts_statut', 'actif')
        club = get_object_or_404(Club, pk=club_id)
        selected = set(request.POST.getlist('contacts'))
        crees = ignores = doublons = 0
        with transaction.atomic():
            for row in rows:
                if str(row['index']) not in selected:
                    ignores += 1; continue
                if not row['valide']:
                    ignores += 1; continue
                if row['email'] and Adherent.objects.filter(club=club, email__iexact=row['email']).exists():
                    doublons += 1; continue
                Adherent.objects.create(club=club, prenom=row['prenom'] or 'Contact', nom=row['nom'] or 'Sans nom', email=row['email'], telephone=row['telephone'], statut=statut)
                crees += 1
        request.session.pop('import_contacts_rows', None)
        messages.success(request, f'Import terminé : {crees} créé(s), {doublons} doublon(s), {ignores} ignoré(s).')
        return redirect('club:liste_adherents')
    else:
        form = ImportGoogleContactsUploadForm()
    return render(request, 'club/import_google_contacts.html', {'form': form})


@club_permission_required('export_data')
def export_adherents_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="adherents.csv"'
    writer = csv.writer(response); writer.writerow(['nom','prenom','email','telephone','statut'])
    for a in Adherent.objects.order_by('nom','prenom'):
        writer.writerow([a.nom,a.prenom,a.email,a.telephone,a.statut])
    return response


@club_permission_required('export_data')
def export_presences_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="presences.csv"'
    writer = csv.writer(response); writer.writerow(['date','activite','adherent','statut'])
    for p in Presence.objects.select_related('seance','seance__activite','adherent').order_by('-seance__date'):
        writer.writerow([p.seance.date,p.seance.activite.nom,str(p.adherent),p.statut])
    return response


@club_permission_required('export_data')
def export_total_application(request):
    """Exporte toutes les données métier dans un ZIP réimportable.

    Les utilisateurs Django et mots de passe ne sont pas inclus volontairement.
    """
    objets = []
    for model in APPLICATION_MODELS:
        objets.extend(list(model.objects.all().order_by('pk')))

    payload = serializers.serialize('json', objets, indent=2)
    manifest = {
        'application': 'Running Club Croisicais',
        'version_export': '8.7',
        'date_export': timezone.now().isoformat(),
        'contenu': 'donnees_metier_sans_utilisateurs_django',
        'modeles': [f'{m._meta.app_label}.{m.__name__}' for m in APPLICATION_MODELS],
    }

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr('donnees_application.json', payload)
    buffer.seek(0)

    response = HttpResponse(buffer.getvalue(), content_type='application/zip')
    filename = f"sauvegarde-running-club-{timezone.now().strftime('%Y%m%d-%H%M%S')}.zip"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@club_permission_required('reset_app')
def importer_total_application(request):
    """Réimporte une sauvegarde totale après confirmation explicite."""
    rapport = None
    if request.method == 'POST':
        fichier = request.FILES.get('fichier')
        confirmation = request.POST.get('confirmation', '').strip()
        if confirmation != 'IMPORTER':
            messages.error(request, 'Confirmation incorrecte. Saisissez exactement IMPORTER.')
        elif not fichier:
            messages.error(request, 'Sélectionnez un fichier ZIP de sauvegarde.')
        else:
            try:
                contenu = fichier.read()
                with zipfile.ZipFile(io.BytesIO(contenu), 'r') as archive:
                    data = archive.read('donnees_application.json').decode('utf-8')
                objets = list(serializers.deserialize('json', data))
                with transaction.atomic():
                    supprimer_donnees_application()
                    for obj in objets:
                        obj.save()
                rapport = f'{len(objets)} objet(s) réimporté(s).'
                messages.success(request, f'Import total terminé : {rapport}')
                return redirect('club:tableau_bord')
            except Exception as exc:
                messages.error(request, f'Import impossible : {exc}')
    return render(request, 'club/import_total_application.html', {'rapport': rapport})


@club_permission_required('reset_app')
def remise_a_blanc(request):
    if request.method == 'POST' and request.POST.get('confirmation') == 'REMETTRE A BLANC':
        supprimer_donnees_application()
        messages.success(request, 'Application remise à blanc.'); return redirect('club:tableau_bord')
    return render(request, 'club/remise_a_blanc.html')

# =============================================================================
# V8.4 - Adhésions saisonnières et renouvellements
# =============================================================================

@club_permission_required('inscriptions_view')
def liste_adhesions_saison(request):
    form = AdhesionSaisonFilterForm(request.GET or None)
    qs = AdhesionSaison.objects.select_related('adherent', 'saison', 'adherent__club').order_by('-saison__date_debut', 'adherent__nom', 'adherent__prenom')
    if form.is_valid():
        if form.cleaned_data.get('saison'):
            qs = qs.filter(saison=form.cleaned_data['saison'])
        if form.cleaned_data.get('statut'):
            qs = qs.filter(statut=form.cleaned_data['statut'])
        q = form.cleaned_data.get('q')
        if q:
            qs = recherche_intelligente_adherents(qs, q, prefix='adherent__')
    return render(request, 'club/liste_adhesions_saison.html', {'form': form, 'adhesions': qs})


@club_permission_required('inscriptions_change')
def creer_adhesion_saison(request):
    recherche = request.POST.get('recherche_adherent') or request.GET.get('q', '')
    form = AdhesionSaisonForm(request.POST or None, recherche_adherent=recherche)
    if request.method == 'POST' and form.is_valid():
        adhesion = form.save()
        messages.success(request, 'Adhésion / réadhésion saisonnière créée.')
        return redirect(f"{reverse('club:liste_adhesions_saison')}?saison={adhesion.saison_id}")
    return render(request, 'club/formulaire_adhesion_saison.html', {'form': form, 'titre': 'Créer une adhésion / réadhésion saisonnière', 'recherche_adherent': recherche})


@club_permission_required('inscriptions_change')
def modifier_adhesion_saison(request, adhesion_id):
    adhesion = get_object_or_404(AdhesionSaison, pk=adhesion_id)
    recherche = request.POST.get('recherche_adherent') or request.GET.get('q', '')
    form = AdhesionSaisonForm(request.POST or None, instance=adhesion, recherche_adherent=recherche)
    if request.method == 'POST' and form.is_valid():
        adhesion = form.save()
        messages.success(request, 'Adhésion saisonnière modifiée. Les prochaines inscriptions d’activités utiliseront cette date par défaut.')
        return redirect(f"{reverse('club:liste_adhesions_saison')}?saison={adhesion.saison_id}")
    return render(request, 'club/formulaire_adhesion_saison.html', {'form': form, 'titre': 'Modifier une adhésion saisonnière', 'recherche_adherent': recherche, 'adhesion': adhesion})


@club_permission_required('inscriptions_change')
def adhesion_groupe_saison(request):
    form = AdhesionGroupeSaisonChoixForm(request.POST or request.GET or None)
    saison = None
    adherents = Adherent.objects.none()
    lignes = []
    adhesions_existantes = {}
    if form.is_valid():
        saison = form.cleaned_data['saison']
        date_defaut = form.cleaned_data['date_adhesion_defaut']
        statut = form.cleaned_data['statut']
        adherents = recherche_intelligente_adherents(
            Adherent.objects.filter(club=saison.club, statut__in=['actif', 'invite']),
            request.GET.get('q', '') or request.POST.get('q', '')
        )
        adhesions_existantes = {a.adherent_id: a for a in AdhesionSaison.objects.filter(saison=saison)}
        if request.method == 'POST' and request.POST.get('action') == 'enregistrer':
            selection_ids = {int(value) for value in request.POST.getlist('adherents') if value.isdigit()}
            crees = modifies = desactives = dates_corrigees = 0
            from datetime import date as _date
            with transaction.atomic():
                for adherent in adherents:
                    adhesion = adhesions_existantes.get(adherent.id)
                    if adherent.id in selection_ids:
                        date_value = request.POST.get(f'date_adhesion_{adherent.id}') or date_defaut
                        if isinstance(date_value, str):
                            try:
                                date_value = _date.fromisoformat(date_value)
                            except ValueError:
                                date_value = date_defaut
                                dates_corrigees += 1
                        if date_value < saison.date_debut:
                            date_value = saison.date_debut
                            dates_corrigees += 1
                        elif date_value > saison.date_fin:
                            date_value = saison.date_fin
                            dates_corrigees += 1
                        if adhesion:
                            adhesion.date_adhesion = date_value
                            adhesion.statut = statut
                            adhesion.save()
                            modifies += 1
                        else:
                            AdhesionSaison.objects.create(adherent=adherent, saison=saison, date_adhesion=date_value, statut=statut)
                            crees += 1
                    else:
                        if adhesion and adhesion.statut in ('actif', 'invite'):
                            adhesion.statut = 'non_renouvele'
                            adhesion.save()
                            desactives += 1
            if dates_corrigees:
                messages.warning(request, f'{dates_corrigees} date(s) ont été ramenées dans les bornes de la saison.')
            messages.success(request, f'Adhésions saisonnières enregistrées : {crees} créée(s), {modifies} modifiée(s), {desactives} non renouvelée(s).')
            return redirect(f"{reverse('club:adhesion_groupe_saison')}?saison={saison.id}&date_adhesion_defaut={date_defaut.isoformat()}&statut={statut}")
        for adherent in adherents:
            adhesion = adhesions_existantes.get(adherent.id)
            lignes.append({
                'adherent': adherent,
                'adhesion': adhesion,
                'checked': bool(adhesion and adhesion.statut in ('actif', 'invite')),
                'date_adhesion': adhesion.date_adhesion if adhesion else date_defaut,
            })
    return render(request, 'club/adhesion_groupe_saison.html', {'form': form, 'saison': saison, 'lignes': lignes})


# =============================================================================
# V7 - Gestion collective des inscriptions aux activités
# =============================================================================

def _filtrer_inscriptions_activites_depuis_form(request):
    """Retourne le formulaire et le queryset filtré des inscriptions aux activités.

    Cette aide est utilisée par la liste classique, la nouvelle vue par
    activité/saison et l'export CSV correspondant, afin que l'écran et
    l'export restent strictement cohérents.
    """
    form = InscriptionActiviteFilterForm(request.GET or None)
    qs = (
        InscriptionActivite.objects
        .select_related('adherent', 'activite', 'saison', 'adherent__club')
        .order_by('activite__nom', 'adherent__nom', 'adherent__prenom', 'adherent__email')
    )
    if form.is_valid():
        if form.cleaned_data.get('saison'):
            qs = qs.filter(saison=form.cleaned_data['saison'])
        if form.cleaned_data.get('activite'):
            qs = qs.filter(activite=form.cleaned_data['activite'])
        if form.cleaned_data.get('adherent'):
            qs = qs.filter(adherent=form.cleaned_data['adherent'])
        if form.cleaned_data.get('active') == '1':
            qs = qs.filter(active=True)
        elif form.cleaned_data.get('active') == '0':
            qs = qs.filter(active=False)

        q = form.cleaned_data.get('q')
        if q:
            # Recherche intelligente multi-mots : chaque terme doit matcher
            # au moins une information utile de l'adhérent.
            for terme in q.split():
                qs = qs.filter(
                    Q(adherent__nom__icontains=terme) |
                    Q(adherent__prenom__icontains=terme) |
                    Q(adherent__email__icontains=terme) |
                    Q(adherent__telephone__icontains=terme)
                )
    return form, qs.distinct()


@club_permission_required('inscriptions_view')
def liste_inscriptions(request):
    form, qs = _filtrer_inscriptions_activites_depuis_form(request)
    qs = qs.order_by('adherent__nom', 'adherent__prenom', 'activite__nom', '-saison__date_debut')
    return render(request, 'club/liste_inscriptions.html', {'form': form, 'inscriptions': qs})


@club_permission_required('inscriptions_view')
def liste_inscriptions_par_activite(request):
    """Liste opérationnelle des adhésions/inscriptions par activité et saison.

    Elle met côte à côte :
    - l'adhésion club de la saison ;
    - l'inscription effective à l'activité ;
    - les coordonnées utiles ;
    - les actions rapides.
    """
    form, inscriptions = _filtrer_inscriptions_activites_depuis_form(request)
    inscriptions = inscriptions.order_by('activite__nom', 'adherent__nom', 'adherent__prenom', 'adherent__email')

    adherent_ids = list(inscriptions.values_list('adherent_id', flat=True))
    saison_ids = list(inscriptions.values_list('saison_id', flat=True))
    adhesions = {
        (a.adherent_id, a.saison_id): a
        for a in AdhesionSaison.objects.filter(
            adherent_id__in=adherent_ids,
            saison_id__in=saison_ids,
        ).select_related('adherent', 'saison')
    }

    lignes = []
    total_actifs = total_inactifs = 0
    activites_resume = {}
    for inscription in inscriptions:
        adhesion = adhesions.get((inscription.adherent_id, inscription.saison_id))
        if inscription.active:
            total_actifs += 1
        else:
            total_inactifs += 1
        activites_resume.setdefault(inscription.activite.nom, {'actives': 0, 'total': 0})
        activites_resume[inscription.activite.nom]['total'] += 1
        if inscription.active:
            activites_resume[inscription.activite.nom]['actives'] += 1
        lignes.append({
            'inscription': inscription,
            'adhesion_saison': adhesion,
            'adherent': inscription.adherent,
        })

    return render(request, 'club/liste_inscriptions_par_activite.html', {
        'form': form,
        'lignes': lignes,
        'total': len(lignes),
        'total_actifs': total_actifs,
        'total_inactifs': total_inactifs,
        'activites_resume': sorted(activites_resume.items()),
    })


@club_permission_required('export_data')
def export_inscriptions_par_activite_csv(request):
    form, inscriptions = _filtrer_inscriptions_activites_depuis_form(request)
    inscriptions = inscriptions.order_by('activite__nom', 'adherent__nom', 'adherent__prenom', 'adherent__email')

    adherent_ids = list(inscriptions.values_list('adherent_id', flat=True))
    saison_ids = list(inscriptions.values_list('saison_id', flat=True))
    adhesions = {
        (a.adherent_id, a.saison_id): a
        for a in AdhesionSaison.objects.filter(adherent_id__in=adherent_ids, saison_id__in=saison_ids)
    }

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="inscriptions_par_activite.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'saison', 'activite', 'nom', 'prenom', 'email', 'telephone',
        'date_premiere_adhesion_connue', 'date_adhesion_saison',
        'date_debut_activite', 'date_fin_activite', 'inscription_active',
        'statut_adhesion_saison'
    ])
    for inscription in inscriptions:
        adhesion = adhesions.get((inscription.adherent_id, inscription.saison_id))
        adherent = inscription.adherent
        writer.writerow([
            inscription.saison.nom,
            inscription.activite.nom,
            adherent.nom,
            adherent.prenom,
            adherent.email,
            adherent.telephone,
            adherent.date_premiere_adhesion or '',
            adhesion.date_adhesion if adhesion else '',
            inscription.date_debut or '',
            inscription.date_fin or '',
            'Oui' if inscription.active else 'Non',
            adhesion.get_statut_display() if adhesion else 'Aucune adhésion saison trouvée',
        ])
    return response


@club_permission_required('inscriptions_change')
def creer_inscription(request):
    form = InscriptionActiviteGlobalForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Inscription à une activité créée.'); return redirect('club:liste_inscriptions')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une inscription à une activité'})


@club_permission_required('inscriptions_change')
def modifier_inscription(request, inscription_id):
    inscription = get_object_or_404(InscriptionActivite, pk=inscription_id)
    form = InscriptionActiviteGlobalForm(request.POST or None, instance=inscription)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Inscription modifiée.'); return redirect('club:liste_inscriptions')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une inscription à une activité'})


@club_permission_required('inscriptions_change')
def retirer_inscription(request, inscription_id):
    """Retire un adhérent d'une activité en préservant les statistiques.

    Si aucun pointage n'existe pour cette activité/saison/adherent,
    l'inscription est supprimée réellement. Si des présences existent,
    l'inscription est seulement clôturée et rendue inactive.
    """
    inscription = get_object_or_404(
        InscriptionActivite.objects.select_related('adherent', 'activite', 'saison'),
        pk=inscription_id,
    )
    presences_count = inscription.nombre_presences_statistiques

    date_retrait_defaut = timezone.localdate()
    if inscription.date_debut and date_retrait_defaut < inscription.date_debut:
        date_retrait_defaut = inscription.date_debut
    if inscription.saison_id and date_retrait_defaut > inscription.saison.date_fin:
        date_retrait_defaut = inscription.saison.date_fin

    if request.method == 'POST':
        date_retrait = date_retrait_defaut
        raw_date = request.POST.get('date_retrait')
        if raw_date:
            try:
                date_retrait = date.fromisoformat(raw_date)
            except ValueError:
                messages.warning(request, 'Date de retrait invalide : la date proposée automatiquement a été utilisée.')

        resultat = inscription.retirer_de_l_activite(date_retrait=date_retrait)
        if resultat == 'supprimee':
            messages.success(request, "L'inscription à l'activité a été supprimée : aucun pointage statistique n'était lié.")
        else:
            messages.warning(
                request,
                "Des pointages existent pour cette activité : l'inscription a été conservée pour l'historique, "
                "puis clôturée et rendue inactive."
            )
        retour = request.POST.get('next') or reverse('club:liste_inscriptions_par_activite')
        return redirect(retour)

    return render(request, 'club/confirmation_retrait_inscription.html', {
        'inscription': inscription,
        'presences_count': presences_count,
        'peut_etre_supprimee': presences_count == 0,
        'date_retrait_defaut': date_retrait_defaut,
        'next': request.GET.get('next', ''),
    })


@club_permission_required('inscriptions_change')
def inscription_groupe_activite(request):
    """
    Inscrit en masse les adhérents d'une saison à une activité.

    Parcours :
    - choisir une saison et une activité ;
    - afficher tous les adhérents de l'association de la saison ;
    - cocher/décocher les adhérents concernés ;
    - permettre une date réelle de début différente par adhérent ;
    - créer/réactiver/mettre à jour les inscriptions cochées ;
    - désactiver les inscriptions décochées pour cette activité et cette saison.
    """
    form = InscriptionGroupeActiviteChoixForm(request.POST or request.GET or None)
    saison = None
    activite = None
    adherents = Adherent.objects.none()
    inscriptions_existantes = {}
    lignes = []

    if form.is_valid():
        saison = form.cleaned_data['saison']
        activite = form.cleaned_data['activite']
        date_debut_defaut = form.cleaned_data['date_debut_defaut']

        adherents = recherche_intelligente_adherents(
            Adherent.objects.filter(club=saison.club, statut__in=['actif', 'invite']),
            request.GET.get('q', '') or request.POST.get('q', '')
        )
        inscriptions_existantes = {
            inscription.adherent_id: inscription
            for inscription in InscriptionActivite.objects.filter(
                saison=saison,
                activite=activite,
            )
        }
        adhesions_saison = {
            adhesion.adherent_id: adhesion
            for adhesion in AdhesionSaison.objects.filter(saison=saison, statut__in=['actif', 'invite'])
        }

        if request.method == 'POST' and request.POST.get('action') == 'enregistrer':
            selection_ids = {int(value) for value in request.POST.getlist('adherents') if value.isdigit()}
            created = updated = reactivated = deactivated = dates_corrigees = erreurs = 0
            details_erreurs = []

            with transaction.atomic():
                for adherent in adherents:
                    inscription = inscriptions_existantes.get(adherent.id)

                    if adherent.id in selection_ids:
                        date_value = request.POST.get(f'date_debut_{adherent.id}') or date_debut_defaut
                        if isinstance(date_value, str):
                            from datetime import date as _date
                            try:
                                date_value = _date.fromisoformat(date_value)
                            except ValueError:
                                date_value = date_debut_defaut
                                dates_corrigees += 1

                        # Sécurité utilisateur : la date d'activité ne peut pas être antérieure
                        # à l'adhésion/réadhésion club de la saison.
                        adhesion_saison = adhesions_saison.get(adherent.id)
                        date_min = adhesion_saison.date_adhesion if adhesion_saison else saison.date_debut
                        if date_value < date_min:
                            date_value = date_min
                            dates_corrigees += 1
                        elif date_value > saison.date_fin:
                            date_value = saison.date_fin
                            dates_corrigees += 1

                        try:
                            if inscription:
                                changed = False
                                if inscription.date_debut != date_value:
                                    inscription.date_debut = date_value
                                    changed = True
                                if not inscription.active:
                                    inscription.active = True
                                    changed = True
                                    reactivated += 1
                                if changed:
                                    inscription.save()
                                    updated += 1
                            else:
                                InscriptionActivite.objects.create(
                                    adherent=adherent,
                                    activite=activite,
                                    saison=saison,
                                    date_debut=date_value,
                                    active=True,
                                )
                                created += 1
                        except ValidationError as exc:
                            erreurs += 1
                            details_erreurs.append(f"{adherent.nom} {adherent.prenom} : {exc.messages[0] if hasattr(exc, 'messages') and exc.messages else exc}")
                    else:
                        if inscription and inscription.active:
                            # Retrait sécurisé : suppression réelle si aucun pointage,
                            # clôture/inactivation si des statistiques existent déjà.
                            inscription.retirer_de_l_activite(date_retrait=timezone.localdate())
                            deactivated += 1

            if dates_corrigees:
                messages.warning(
                    request,
                    f"{dates_corrigees} date(s) ont été automatiquement ramenées dans la période autorisée "
                    f"{saison.date_debut.strftime('%d/%m/%Y')} - {saison.date_fin.strftime('%d/%m/%Y')}."
                )
            if erreurs:
                messages.error(
                    request,
                    f"{erreurs} inscription(s) n'ont pas pu être enregistrée(s). " + " ; ".join(details_erreurs[:5])
                )

            messages.success(
                request,
                f"Inscriptions enregistrées : {created} créée(s), {updated} modifiée(s), "
                f"{reactivated} réactivée(s), {deactivated} désactivée(s)."
            )
            return redirect(f"{reverse('club:inscription_groupe_activite')}?saison={saison.id}&activite={activite.id}&date_debut_defaut={date_debut_defaut.isoformat()}")

        for adherent in adherents:
            inscription = inscriptions_existantes.get(adherent.id)
            adhesion_saison = adhesions_saison.get(adherent.id)
            date_min = adhesion_saison.date_adhesion if adhesion_saison else saison.date_debut
            date_proposee = inscription.date_debut if inscription else max(date_debut_defaut, date_min)
            lignes.append({
                'adherent': adherent,
                'adhesion_saison': adhesion_saison,
                'date_min': date_min,
                'inscription': inscription,
                'checked': bool(inscription and inscription.active),
                'date_debut': date_proposee,
            })

    return render(request, 'club/inscription_groupe_activite.html', {
        'form': form,
        'saison': saison,
        'activite': activite,
        'lignes': lignes,
    })


@club_permission_required('inscriptions_view')
def matrice_inscriptions(request):
    saison = SaisonSportive.objects.filter(pk=request.GET.get('saison')).first() or get_saison_active()
    activites = list(Activite.objects.filter(active=True).order_by('nom'))
    adherents = list(recherche_intelligente_adherents(Adherent.objects.filter(statut__in=['actif', 'invite']), request.GET.get('q', '')))
    inscriptions = set()
    if saison:
        inscriptions = set(InscriptionActivite.objects.filter(saison=saison, active=True).values_list('adherent_id', 'activite_id'))
    lignes = []
    for adherent in adherents:
        lignes.append({'adherent': adherent, 'cases': [{'activite': activite, 'inscrit': (adherent.id, activite.id) in inscriptions} for activite in activites]})
    return render(request, 'club/matrice_inscriptions.html', {'saison': saison, 'saisons': SaisonSportive.objects.order_by('-date_debut'), 'activites': activites, 'lignes': lignes})


# =============================================================================
# V7.6 - Conseil d'administration avec fonctions multiples
# =============================================================================

@club_permission_required('conseil_view')
def liste_conseil(request):
    saison = SaisonSportive.objects.filter(pk=request.GET.get('saison')).first() or get_saison_active()
    recherche = (request.GET.get('q') or '').strip()
    membres = (
        MembreConseilAdministration.objects
        .select_related('adherent', 'saison')
        .prefetch_related('fonctions')
        .annotate(ordre_fonction=Coalesce(Min('fonctions__ordre_affichage'), Value(999), output_field=IntegerField()))
        .order_by('ordre_fonction', 'adherent__nom', 'adherent__prenom', 'adherent__email')
    )
    if saison:
        membres = membres.filter(saison=saison)
    membres = recherche_intelligente_conseil(membres, recherche)
    fonctions = FonctionConseilAdministration.objects.order_by('ordre_affichage', 'nom')
    adherents_qs = Adherent.objects.filter(statut__in=['actif', 'invite']).order_by('nom', 'prenom', 'email')
    if saison:
        adherents_qs = adherents_qs.filter(club=saison.club)
    return render(request, 'club/liste_conseil.html', {
        'membres': membres,
        'saison': saison,
        'saisons': SaisonSportive.objects.order_by('-date_debut'),
        'fonctions': fonctions,
        'recherche': recherche,
        'adherents_disponibles_count': adherents_qs.count(),
        'fonctions_actives_count': FonctionConseilAdministration.objects.filter(active=True).count(),
        'saisons_count': SaisonSportive.objects.count(),
        'mandats_sortants_count': membres.filter(statut_mandat='sortant').count() if saison else 0,
        'cooptations_a_valider_count': membres.filter(a_valider_ag=True).count() if saison else 0,
    })


@club_permission_required('conseil_change')
def liste_fonctions_conseil(request):
    fonctions = FonctionConseilAdministration.objects.order_by('ordre_affichage', 'nom')
    return render(request, 'club/liste_fonctions_conseil.html', {'fonctions': fonctions})


@club_permission_required('conseil_change')
def creer_fonction_conseil(request):
    form = FonctionConseilAdministrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Fonction créée avec succès.')
        return redirect('club:liste_fonctions_conseil')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': "Créer une fonction du conseil"})


@club_permission_required('conseil_change')
def modifier_fonction_conseil(request, fonction_id):
    fonction = get_object_or_404(FonctionConseilAdministration, pk=fonction_id)
    form = FonctionConseilAdministrationForm(request.POST or None, instance=fonction)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Fonction modifiée avec succès.')
        return redirect('club:liste_fonctions_conseil')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': "Modifier une fonction du conseil"})


@club_permission_required('conseil_change')
def supprimer_fonction_conseil(request, fonction_id):
    fonction = get_object_or_404(FonctionConseilAdministration, pk=fonction_id)
    if request.method == 'POST':
        if fonction.membres_conseil.exists():
            fonction.active = False
            fonction.save()
            messages.warning(request, 'Fonction utilisée : elle a été désactivée plutôt que supprimée.')
        else:
            fonction.delete()
            messages.success(request, 'Fonction supprimée.')
        return redirect('club:liste_fonctions_conseil')
    return render(request, 'club/confirmation.html', {'titre': 'Supprimer cette fonction ?', 'message': fonction.nom})


@club_permission_required('conseil_change')
def ajouter_membres_conseil_groupe(request):
    """Ajout groupé au conseil depuis les adhérents avec une ou plusieurs fonctions."""
    saison = SaisonSportive.objects.filter(pk=request.POST.get('saison') or request.GET.get('saison')).first() or get_saison_active()
    fonctions_selectionnees = request.POST.getlist('fonctions') or request.GET.getlist('fonctions')
    adherents = recherche_intelligente_adherents(Adherent.objects.filter(statut__in=['actif', 'invite']).select_related('club'), request.GET.get('q', ''))
    if saison:
        adherents = adherents.filter(club=saison.club)
    fonctions = FonctionConseilAdministration.objects.filter(active=True).order_by('ordre_affichage', 'nom')

    if request.method == 'POST':
        selected_ids = request.POST.getlist('adherents')
        fonctions_qs = fonctions.filter(id__in=fonctions_selectionnees)
        if not saison or not fonctions_qs.exists():
            messages.error(request, 'Sélectionnez une saison et au moins une fonction.')
            return redirect('club:ajouter_membres_conseil_groupe')
        crees = reactives = ignores = 0
        with transaction.atomic():
            for adherent in adherents.filter(id__in=selected_ids):
                obj, created = MembreConseilAdministration.objects.get_or_create(
                    adherent=adherent,
                    saison=saison,
                    defaults={'date_debut': saison.date_debut, 'date_fin': saison.date_fin, 'actif': True, 'ordre_affichage': 100},
                )
                obj.actif = True
                obj.save()
                obj.fonctions.add(*fonctions_qs)
                if created:
                    crees += 1
                else:
                    reactives += 1
            ignores = adherents.count() - len(selected_ids)
        messages.success(request, f'Conseil mis à jour : {crees} ajouté(s), {reactives} mis à jour/réactivé(s), {ignores} non sélectionné(s).')
        return redirect('club:liste_conseil')

    membres_existants = set(MembreConseilAdministration.objects.filter(saison=saison, actif=True).values_list('adherent_id', flat=True)) if saison else set()
    return render(request, 'club/ajout_groupe_conseil.html', {
        'saison': saison,
        'saisons': SaisonSportive.objects.select_related('club').order_by('-date_debut', 'club__nom'),
        'fonctions': fonctions,
        'fonctions_selectionnees': [int(x) for x in fonctions_selectionnees if str(x).isdigit()],
        'adherents': adherents,
        'membres_existants': membres_existants,
        'adherents_disponibles_count': adherents.count(),
        'fonctions_actives_count': fonctions.count(),
    })


@club_permission_required('conseil_change')
def creer_membre_conseil(request):
    recherche = request.POST.get('recherche_adherent') or request.GET.get('q', '')
    form = MembreConseilAdministrationForm(request.POST or None, recherche_adherent=recherche)
    if request.method == 'POST':
        if form.is_valid():
            membre = form.save()
            messages.success(request, 'Membre du conseil ajouté. La liste est actualisée avec le nouveau classement.')
            return redirect(f"{reverse('club:liste_conseil')}?saison={membre.saison_id}")
        messages.error(request, 'Le membre n’a pas été ajouté : vérifiez les champs du formulaire.')
    return render(request, 'club/formulaire_membre_conseil.html', {
        'form': form,
        'titre': "Ajouter un membre du conseil d'administration",
        'recherche_adherent': recherche,
        'mode': 'creation',
        'adherents_disponibles_count': Adherent.objects.filter(statut__in=['actif', 'invite']).count(),
        'fonctions_actives_count': FonctionConseilAdministration.objects.filter(active=True).count(),
        'saisons_count': SaisonSportive.objects.count(),
    })


@club_permission_required('conseil_change')
def modifier_membre_conseil(request, membre_id):
    membre = get_object_or_404(MembreConseilAdministration.objects.select_related('adherent', 'saison').prefetch_related('fonctions'), pk=membre_id)
    recherche = request.POST.get('recherche_adherent') or request.GET.get('q', '')
    form = MembreConseilAdministrationForm(request.POST or None, instance=membre, recherche_adherent=recherche)
    if request.method == 'POST':
        if form.is_valid():
            membre = form.save()
            messages.success(request, 'Membre du conseil modifié. La liste est actualisée avec les modifications apportées.')
            return redirect(f"{reverse('club:liste_conseil')}?saison={membre.saison_id}")
        messages.error(request, 'Le membre n’a pas été modifié : vérifiez les champs du formulaire.')
    return render(request, 'club/formulaire_membre_conseil.html', {
        'form': form,
        'titre': "Modifier un membre du conseil d'administration",
        'recherche_adherent': recherche,
        'mode': 'modification',
        'membre': membre,
        'adherents_disponibles_count': Adherent.objects.filter(statut__in=['actif', 'invite']).count(),
        'fonctions_actives_count': FonctionConseilAdministration.objects.filter(active=True).count(),
    })


@club_permission_required('conseil_change')
def supprimer_membre_conseil(request, membre_id):
    membre = get_object_or_404(MembreConseilAdministration, pk=membre_id)
    if request.method == 'POST':
        membre.delete()
        messages.success(request, 'Membre retiré du conseil.')
        return redirect('club:liste_conseil')
    return render(request, 'club/confirmation.html', {
        'titre': 'Retirer ce membre du conseil ?',
        'message': f'{membre.adherent} - {membre.saison}',
    })


# =============================================================================
# V7 - Événements club avec réponses sécurisées
# =============================================================================

@club_permission_required('evenements_view')
def liste_evenements(request):
    evenements = EvenementClub.objects.select_related('club','saison').annotate(
        nb_oui=Count('reponses', filter=Q(reponses__reponse='oui')),
        nb_non=Count('reponses', filter=Q(reponses__reponse='non')),
        nb_attente=Count('reponses', filter=Q(reponses__reponse='en_attente')),
    ).order_by('-date_debut')
    return render(request, 'club/liste_evenements.html', {'evenements': evenements})


@club_permission_required('evenements_change')
def creer_evenement(request):
    form = EvenementClubForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        evenement = form.save(); messages.success(request, 'Événement créé.'); return redirect('club:detail_evenement', evenement.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un événement club'})


@club_permission_required('evenements_view')
def detail_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub.objects.select_related('club','saison'), pk=evenement_id)
    reponses = evenement.reponses.select_related('adherent').prefetch_related('accompagnants').order_by('adherent__nom', 'nom_externe')
    return render(request, 'club/detail_evenement.html', {'evenement': evenement, 'reponses': reponses})


@club_permission_required('evenements_change')
def modifier_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub, pk=evenement_id)
    form = EvenementClubForm(request.POST or None, instance=evenement)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Événement modifié.'); return redirect('club:detail_evenement', evenement.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un événement club'})


@club_permission_required('evenements_change')
def inviter_adherents_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub, pk=evenement_id)
    if request.method == 'POST':
        adherents = recherche_intelligente_adherents(Adherent.objects.filter(club=evenement.club, statut__in=['actif', 'invite']), '')
        crees = 0
        with transaction.atomic():
            for adherent in adherents:
                obj, created = ReponseEvenement.objects.get_or_create(evenement=evenement, adherent=adherent, defaults={'email': adherent.email})
                if created:
                    crees += 1
        messages.success(request, f'{crees} invitation(s) préparée(s). Les liens sécurisés sont disponibles dans le détail de l’événement.')
    return redirect('club:detail_evenement', evenement.id)


@club_permission_required('evenements_change')
def ajouter_reponse_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub, pk=evenement_id)
    form = ReponseEvenementAdminForm(request.POST or None, evenement=evenement)
    if request.method == 'POST' and form.is_valid():
        reponse = form.save(); messages.success(request, 'Réponse ajoutée.'); return redirect('club:detail_evenement', reponse.evenement_id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Ajouter une réponse événement'})


def repondre_evenement(request, token):
    reponse = get_object_or_404(ReponseEvenement.objects.select_related('evenement','adherent'), token=token)
    evenement = reponse.evenement
    form = ReponseEvenementPublicForm(request.POST or None, instance=reponse, evenement=evenement)
    if request.method == 'POST' and form.is_valid():
        nb_accompagnants = form.cleaned_data.get('nb_accompagnants') or 0
        reponse = form.save()
        reponse.accompagnants.all().delete()
        for i in range(nb_accompagnants):
            AccompagnantEvenement.objects.create(reponse=reponse, prenom=f'Accompagnant {i+1}', nom='À préciser')
        messages.success(request, 'Votre réponse a été enregistrée.')
        return render(request, 'club/reponse_publique_ok.html', {'titre': 'Réponse enregistrée', 'message': 'Merci, votre réponse a bien été prise en compte.'})
    return render(request, 'club/repondre_evenement.html', {'form': form, 'reponse': reponse, 'evenement': evenement})


# =============================================================================
# V7 - Course nature et bénévoles
# =============================================================================

@club_permission_required('course_nature_view')
def liste_courses_nature(request):
    courses = CourseNature.objects.select_related('club','saison').annotate(nb_benevoles=Count('benevoles', filter=Q(benevoles__disponibilite='oui'))).order_by('-date')
    return render(request, 'club/liste_courses_nature.html', {'courses': courses})


@club_permission_required('course_nature_change')
def creer_course_nature(request):
    form = CourseNatureForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        course = form.save(); messages.success(request, 'Course nature créée.'); return redirect('club:detail_course_nature', course.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une course nature'})


@club_permission_required('course_nature_view')
def detail_course_nature(request, course_id):
    course = get_object_or_404(CourseNature.objects.select_related('club','saison'), pk=course_id)
    services = course.services.annotate(nb_oui=Count('benevoles', filter=Q(benevoles__disponibilite='oui'))).order_by('ordre_affichage','type_service')
    benevoles = course.benevoles.select_related('service','adherent').order_by('service__ordre_affichage','nom','prenom')
    return render(request, 'club/detail_course_nature.html', {'course': course, 'services': services, 'benevoles': benevoles})


@club_permission_required('course_nature_change')
def modifier_course_nature(request, course_id):
    course = get_object_or_404(CourseNature, pk=course_id)
    form = CourseNatureForm(request.POST or None, instance=course)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Course nature modifiée.'); return redirect('club:detail_course_nature', course.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une course nature'})


@club_permission_required('course_nature_change')
def creer_services_defaut_course(request, course_id):
    course = get_object_or_404(CourseNature, pk=course_id)
    if request.method == 'POST':
        defaults = [
            ('remise_dossards', 'Remise des dossards', 6), ('securite', 'Sécurité / signaleurs', 20),
            ('ravitaillement', 'Ravitaillement', 8), ('restauration', 'Restauration', 10),
            ('logistique', 'Logistique', 8), ('communication', 'Communication', 3),
            ('accueil', 'Accueil participants', 4), ('parcours', 'Balisage / parcours', 8),
        ]
        for ordre, (type_service, nom, capacite) in enumerate(defaults, start=1):
            ServiceCourseNature.objects.get_or_create(course=course, type_service=type_service, defaults={'nom': nom, 'capacite_souhaitee': capacite, 'ordre_affichage': ordre})
        messages.success(request, 'Services par défaut créés ou déjà existants.')
    return redirect('club:detail_course_nature', course.id)


@club_permission_required('course_nature_change')
def ajouter_service_course(request, course_id):
    course = get_object_or_404(CourseNature, pk=course_id)
    form = ServiceCourseNatureForm(request.POST or None, course=course)
    if request.method == 'POST' and form.is_valid():
        service = form.save(); messages.success(request, 'Service ajouté.'); return redirect('club:detail_course_nature', service.course_id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Ajouter un service'})


@club_permission_required('course_nature_change')
def ajouter_benevole_course(request, course_id):
    course = get_object_or_404(CourseNature, pk=course_id)
    form = BenevoleCourseNatureForm(request.POST or None, course=course)
    if request.method == 'POST' and form.is_valid():
        benevole = form.save(); messages.success(request, 'Bénévole ajouté.'); return redirect('club:detail_course_nature', benevole.course_id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Ajouter un bénévole'})


@club_permission_required('course_nature_change')
def inviter_adherents_course(request, course_id):
    course = get_object_or_404(CourseNature, pk=course_id)
    if request.method == 'POST':
        crees = 0
        with transaction.atomic():
            for adherent in recherche_intelligente_adherents(Adherent.objects.filter(club=course.club, statut__in=['actif', 'invite']), ''):
                obj, created = BenevoleCourseNature.objects.get_or_create(course=course, adherent=adherent)
                if created:
                    crees += 1
        messages.success(request, f'{crees} bénévole(s) adhérent(s) préparé(s). Les liens sécurisés sont disponibles dans le détail de la course.')
    return redirect('club:detail_course_nature', course.id)


def repondre_benevolat_course(request, token):
    benevole = get_object_or_404(BenevoleCourseNature.objects.select_related('course','service','adherent'), token=token)
    form = BenevoleCourseNaturePublicForm(request.POST or None, instance=benevole, course=benevole.course)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Votre réponse bénévole a été enregistrée.')
        return render(request, 'club/reponse_publique_ok.html', {'titre': 'Réponse enregistrée', 'message': 'Merci pour votre retour.'})
    return render(request, 'club/repondre_benevolat_course.html', {'form': form, 'benevole': benevole, 'course': benevole.course})
