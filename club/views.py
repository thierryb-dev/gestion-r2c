import csv
import io
import json
import logging
import zipfile
from datetime import date, timedelta
from django.contrib import messages
from django.core import serializers
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q, Min, Value, IntegerField
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    ActiviteForm, AdherentForm, AnnulationSeanceForm, ClubForm, ImportGoogleContactsUploadForm,
    AdhesionSaisonForm, AdhesionSaisonFilterForm, AdhesionGroupeSaisonChoixForm, PreparationSaisonForm,
    InscriptionActiviteForm, InscriptionActiviteGlobalForm, InscriptionActiviteFilterForm, InscriptionGroupeActiviteChoixForm,
    FonctionConseilAdministrationForm, MembreConseilAdministrationForm, EvenementClubForm, ReponseEvenementAdminForm, ReponseEvenementPublicForm,
    ManifestationForm, ServiceManifestationForm, BenevoleManifestationForm, BenevoleManifestationPublicForm,
    SaisonSportiveForm, SeanceForm, SondageSeanceForm, LieuSeanceForm, ReponseSondageSeancePublicForm, StatistiquesFilterForm, extraire_contacts_google_csv,
)
from .models import (
    Activite, Adherent, Club, AdhesionSaison, InscriptionActivite, Presence, SaisonSportive, Seance, LieuSeance,
    FonctionConseilAdministration, MembreConseilAdministration, EvenementClub, ReponseEvenement, AccompagnantEvenement,
    Manifestation, ServiceManifestation, BenevoleManifestation, ReponseSondageSeance,
)
from .permissions import club_permission_required
from .statistics import statistiques_collectives, statistiques_individuelles
from .services.adhesions import construire_lignes_preparation, appliquer_preparation_saison


logger = logging.getLogger(__name__)

MAX_BACKUP_ZIP_SIZE = 10 * 1024 * 1024
MAX_BACKUP_UNCOMPRESSED_SIZE = 50 * 1024 * 1024
MAX_BACKUP_FILES = 10
MAX_BACKUP_OBJECTS = 100_000
MAX_CONTACT_CSV_SIZE = 2 * 1024 * 1024

CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")


def securiser_cellule_csv(valeur):
    """Neutralise les cellules susceptibles d'être interprétées comme formules."""
    if valeur is None:
        return ""
    texte = str(valeur)
    if texte.lstrip(" \t\r\n").startswith(CSV_FORMULA_PREFIXES):
        return "'" + texte
    return texte


def club_requis(request):
    club = get_club_organisation(request)
    if club is None:
        raise PermissionDenied("Aucune association n'est liée à cette organisation.")
    return club


def exiger_superutilisateur(request):
    if not request.user.is_authenticated or not request.user.is_superuser:
        raise PermissionDenied("Cette opération est réservée aux superutilisateurs.")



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

def get_club_organisation(request):
    """
    Retourne le Club lié à l'association active de l'utilisateur.
    """
    organization = getattr(request, 'organization', None)

    if organization is None:
        return None

    return getattr(organization, 'legacy_club', None)

def get_saison_active(request):
    club = get_club_organisation(request)

    if club is None:
        return None

    return (
        SaisonSportive.objects
        .filter(
            club=club,
            active=True,
            cloturee=False,
        )
        .select_related("club")
        .first()
    )


def construire_parcours_utilisateur(request):
    """Construit une liste d'étapes opérationnelles pour guider le club.

    Le but est d'éviter les impasses dans le parcours : conseil avant adhérents,
    séance avant lieux, pointage avant inscriptions, etc.
    """
    club = get_club_organisation(request)
    saison = get_saison_active(request)

    if club is None:
        has_club = False
        has_saison = False
        has_activite = False
        has_adherent = False
        has_adhesion = False
        has_inscription = False
        has_lieu_rdv = False
        has_lieu_spot = False
        has_seance = False
    else:
        has_club = True
        has_saison = SaisonSportive.objects.filter(club=club).exists()
        has_activite = Activite.objects.filter(club=club, active=True).exists()
        has_adherent = Adherent.objects.filter(club=club, statut__in=['actif', 'invite']).exists()
        has_adhesion = AdhesionSaison.objects.filter(saison__club=club, statut__in=['actif', 'invite']).exists()
        has_inscription = InscriptionActivite.objects.filter(saison__club=club, active=True).exists()
        has_lieu_rdv = LieuSeance.objects.filter(club=club, actif=True, type_lieu__in=['rendez_vous', 'mixte']).exists()
        has_lieu_spot = LieuSeance.objects.filter(club=club, actif=True, type_lieu__in=['seance', 'mixte']).exists()
        has_seance = Seance.objects.filter(club=club).exists()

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
    Manifestation,
    ServiceManifestation,
    BenevoleManifestation,
]


def objets_application_club(club):
    """Retourne les objets métier appartenant exclusivement au club indiqué.

    L'organisation, le club, les utilisateurs et les memberships ne font pas
    partie de cette sauvegarde métier. Ils constituent l'identité permanente
    du tenant et ne doivent jamais être supprimés lors d'une remise à blanc.
    """
    return [
        *Activite.objects.filter(club=club).order_by('pk'),
        *SaisonSportive.objects.filter(club=club).order_by('pk'),
        *Adherent.objects.filter(club=club).order_by('pk'),
        *AdhesionSaison.objects.filter(saison__club=club).order_by('pk'),
        *InscriptionActivite.objects.filter(saison__club=club).order_by('pk'),
        *LieuSeance.objects.filter(club=club).order_by('pk'),
        *Seance.objects.filter(club=club).order_by('pk'),
        *Presence.objects.filter(seance__club=club).order_by('pk'),
        *ReponseSondageSeance.objects.filter(seance__club=club).order_by('pk'),
        *FonctionConseilAdministration.objects.filter(club=club).order_by('pk'),
        *MembreConseilAdministration.objects.filter(saison__club=club).order_by('pk'),
        *EvenementClub.objects.filter(club=club).order_by('pk'),
        *ReponseEvenement.objects.filter(evenement__club=club).order_by('pk'),
        *AccompagnantEvenement.objects.filter(reponse__evenement__club=club).order_by('pk'),
        *Manifestation.objects.filter(club=club).order_by('pk'),
        *ServiceManifestation.objects.filter(manifestation__club=club).order_by('pk'),
        *BenevoleManifestation.objects.filter(manifestation__club=club).order_by('pk'),
    ]


@transaction.atomic
def supprimer_donnees_application(club):
    """Supprime uniquement les données métier du club actif.

    Cette fonction conserve volontairement :
    - l'Organization ;
    - le Club lié ;
    - les utilisateurs ;
    - les OrganizationMembership.

    Elle peut donc être utilisée sans casser l'espace SaaS de l'association et
    sans toucher aux données des autres tenants.
    """
    suppressions = {}

    def supprimer(cle, queryset):
        nombre, _ = queryset.delete()
        suppressions[cle] = nombre

    supprimer(
        'accompagnants_evenements',
        AccompagnantEvenement.objects.filter(reponse__evenement__club=club),
    )
    supprimer(
        'reponses_evenements',
        ReponseEvenement.objects.filter(evenement__club=club),
    )
    supprimer(
        'benevoles_manifestations',
        BenevoleManifestation.objects.filter(manifestation__club=club),
    )
    supprimer(
        'services_manifestations',
        ServiceManifestation.objects.filter(manifestation__club=club),
    )
    supprimer('manifestations', Manifestation.objects.filter(club=club))
    supprimer(
        'reponses_sondages',
        ReponseSondageSeance.objects.filter(seance__club=club),
    )
    supprimer('presences', Presence.objects.filter(seance__club=club))
    supprimer('seances', Seance.objects.filter(club=club))
    supprimer('lieux', LieuSeance.objects.filter(club=club))
    supprimer(
        'inscriptions',
        InscriptionActivite.objects.filter(saison__club=club),
    )
    supprimer('adhesions', AdhesionSaison.objects.filter(saison__club=club))
    supprimer(
        'membres_conseil',
        MembreConseilAdministration.objects.filter(saison__club=club),
    )
    supprimer(
        'fonctions_conseil',
        FonctionConseilAdministration.objects.filter(club=club),
    )
    supprimer('evenements', EvenementClub.objects.filter(club=club))
    supprimer('adherents', Adherent.objects.filter(club=club))
    supprimer('activites', Activite.objects.filter(club=club))
    supprimer('saisons', SaisonSportive.objects.filter(club=club))

    logger.info(
        'Remise à blanc métier terminée pour club_id=%s suppressions=%s',
        club.pk,
        suppressions,
    )
    return suppressions


@club_permission_required('dashboard')
def tableau_bord(request):
    club = get_club_organisation(request)
    saison = get_saison_active(request)
    etapes = construire_parcours_utilisateur(request)
    return render(request, 'club/tableau_bord.html', {
        'club': club,
        'saison': saison,
        'etapes_parcours': etapes,
        'progression_parcours': progression_parcours(etapes),
        'nb_adherents': Adherent.objects.filter(club=club, statut='actif').count() if club else 0,
        'nb_adherents_saison': saison.adhesions.filter(statut__in=['actif', 'invite']).values('adherent').distinct().count() if saison else 0,
        'nb_inscriptions_actives': InscriptionActivite.objects.filter(saison__club=club, active=True).count() if club else 0,
        'nb_lieux': LieuSeance.objects.filter(club=club, actif=True).count() if club else 0,
        'nb_seances_a_pointer': Seance.objects.filter(club=club, annulee=False, cloturee=False).count() if club else 0,
        'prochaines_seances': Seance.objects.select_related('activite','saison','club','lieu_rendez_vous_obj','lieu_seance_obj').filter(club=club, annulee=False).order_by('date')[:8] if club else Seance.objects.none(),
    })


@club_permission_required('association_view')
def fiche_association(request):
    club = get_club_organisation(request)
    return render(request, 'club/fiche_association.html', {'club': club})


@club_permission_required('association_change')
def modifier_association(request):
    club = get_club_organisation(request)
    if club is None:
        messages.error(request, "Aucune association n'est liée à votre organisation.")
        return redirect('club:tableau_bord')
    form = ClubForm(request.POST or None, instance=club)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Association enregistrée.'); return redirect('club:fiche_association')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier l’association'})


@club_permission_required('activites_change')
def liste_activites(request):
    club = club_requis(request)
    return render(request, 'club/liste_activites.html', {'activites': Activite.objects.filter(club=club).order_by('nom')})


@club_permission_required('activites_change')
def creer_activite(request):
    form = ActiviteForm(request.POST or None, initial={'active': True})
    if request.method == 'POST' and form.is_valid():
        activite = form.save(commit=False)
        activite.club = club_requis(request)
        activite.save()
        messages.success(request, 'Activité créée.')
        return redirect('club:liste_activites')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une activité'})


@club_permission_required('activites_change')
def modifier_activite(request, activite_id):
    activite = get_object_or_404(Activite, pk=activite_id, club=club_requis(request))
    form = ActiviteForm(request.POST or None, instance=activite)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Activité modifiée.'); return redirect('club:liste_activites')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier une activité'})


@club_permission_required('saisons_change')
def liste_saisons(request):
    club = club_requis(request)
    saisons = SaisonSportive.objects.filter(club=club).select_related('club').annotate(nb_adherents=Count('adhesions__adherent', filter=Q(adhesions__statut__in=['actif', 'invite']), distinct=True)).order_by('club__nom','-date_debut')
    return render(request, 'club/liste_saisons.html', {'saisons': saisons})


@club_permission_required('saisons_change')
def creer_saison(request):
    club = club_requis(request)

    form = SaisonSportiveForm(
        request.POST or None,
        club=club,
        initial={
            'active': True,
            'cloturee': False,
        },
    )

    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Saison créée.')
        return redirect('club:liste_saisons')

    return render(
        request,
        'club/formulaire.html',
        {
            'form': form,
            'titre': 'Créer une saison sportive',
        },
    )


@club_permission_required('saisons_change')
def modifier_saison(request, saison_id):
    club = club_requis(request)

    saison = get_object_or_404(
        SaisonSportive,
        pk=saison_id,
        club=club,
    )

    form = SaisonSportiveForm(
        request.POST or None,
        instance=saison,
        club=club,
    )

    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Saison modifiée.')
        return redirect('club:liste_saisons')

    return render(
        request,
        'club/formulaire.html',
        {
            'form': form,
            'titre': 'Modifier une saison sportive',
        },
    )


@club_permission_required('saisons_change')
def preparer_saison_suivante(request):
    """Assistant de passage d'une saison à la suivante.

    Les membres actifs de la saison source sont proposés. Les personnes cochées
    sont renouvelées ; les autres sont explicitement enregistrées comme non
    renouvelées dans la saison cible.
    """
    club = club_requis(request)
    form = PreparationSaisonForm(request.POST or request.GET or None, club=club)
    lignes = []
    source = cible = None
    recherche = request.POST.get('q', '') or request.GET.get('q', '')

    if form.is_valid():
        source = form.cleaned_data['saison_source']
        cible = form.cleaned_data['saison_cible']
        lignes = construire_lignes_preparation(source, cible, recherche)

        if request.method == 'POST' and request.POST.get('action') == 'enregistrer':
            renouveler_ids = {
                int(value) for value in request.POST.getlist('renouveler')
                if value.isdigit()
            }
            dates = {}
            for ligne in lignes:
                valeur = request.POST.get(f'date_{ligne.adherent.pk}', '')
                try:
                    dates[ligne.adherent.pk] = date.fromisoformat(valeur)
                except (TypeError, ValueError):
                    dates[ligne.adherent.pk] = cible.date_debut

            resultats = appliquer_preparation_saison(
                source, cible, renouveler_ids, dates,
            )
            messages.success(
                request,
                'Préparation terminée : '
                f"{resultats['renouveles']} renouvellement(s), "
                f"{resultats['non_renouveles']} non-renouvellement(s), "
                f"{resultats['modifies']} décision(s) mise(s) à jour.",
            )
            return redirect(
                f"{reverse('club:preparer_saison_suivante')}?"
                f"saison_source={source.pk}&saison_cible={cible.pk}"
            )

    return render(request, 'club/preparer_saison_suivante.html', {
        'form': form,
        'lignes': lignes,
        'saison_source': source,
        'saison_cible': cible,
        'q': recherche,
    })


@club_permission_required('adherents_view')
def liste_adherents(request):
    q = request.GET.get('q', '').strip()

    if request.organization is None:
        qs = Adherent.objects.none()
    else:
        qs = recherche_intelligente_adherents(
            Adherent.objects.select_related('club').filter(
                club=request.organization.legacy_club
            ),
            q,
        )

    return render(
        request,
        'club/liste_adherents.html',
        {'adherents': qs, 'q': q},
    )


@club_permission_required('adherents_change')
def creer_adherent(request):
    club = club_requis(request)
    form = AdherentForm(request.POST or None, club=club)
    if request.method == 'POST' and form.is_valid():
        adherent = form.save()
        messages.success(request, 'Adhérent créé.')
        return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un adhérent'})


@club_permission_required('adherents_view')
def fiche_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent.objects.select_related('club'), pk=adherent_id, club=club_requis(request))
    saison = get_saison_active(request)
    return render(request, 'club/fiche_adherent.html', {
        'adherent': adherent,
        'saison': saison,
        'stats': statistiques_individuelles(adherent, saison=saison),
        'adhesions': adherent.adhesions_saison.select_related('saison').order_by('-saison__date_debut'),
        'inscriptions': adherent.inscriptions_activites.select_related('activite','saison').order_by('-saison__date_debut','activite__nom'),
        'presences': adherent.presences.select_related('seance','seance__activite').order_by('-seance__date')[:20],
        'peut_etre_supprime': adherent.peut_etre_supprime,
    })


@club_permission_required('adherents_change')
def modifier_adherent(request, adherent_id):
    club = club_requis(request)
    adherent = get_object_or_404(Adherent, pk=adherent_id, club=club)
    form = AdherentForm(request.POST or None, instance=adherent, club=club)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Adhérent modifié.'); return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un adhérent'})


@club_permission_required('adherents_delete')
def supprimer_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id, club=club_requis(request))
    if request.method == 'POST':
        try:
            adherent.delete(); messages.success(request, 'Adhérent supprimé.'); return redirect('club:liste_adherents')
        except ValidationError:
            adherent.statut = 'archive'
            adherent.save(update_fields=['statut'])
            messages.warning(
                request,
                "Cette personne possède un historique de pointage : elle a été archivée au lieu d’être supprimée.",
            )
            return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/confirmation.html', {'titre': 'Supprimer l’adhérent', 'message': f'Supprimer {adherent} ?', 'retour': reverse('club:fiche_adherent', args=[adherent.id])})


@club_permission_required('adherents_change')
def ajouter_activite_adherent(request, adherent_id):
    adherent = get_object_or_404(Adherent, pk=adherent_id, club=club_requis(request))
    form = InscriptionActiviteForm(request.POST or None, adherent=adherent)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Activité ajoutée à l’adhérent.'); return redirect('club:fiche_adherent', adherent.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': f'Ajouter une activité à {adherent}'})



@club_permission_required('seances_view')
def liste_lieux_seance(request):
    recherche = (request.GET.get('q') or '').strip()
    type_lieu = (request.GET.get('type_lieu') or '').strip()
    qs = LieuSeance.objects.filter(club=club_requis(request)).order_by('nom', 'commune')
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
        lieu = form.save(commit=False)
        lieu.club = club_requis(request)
        lieu.save()
        messages.success(request, 'Lieu enregistré. Il est maintenant disponible dans les formulaires de séance.')
        return redirect('club:liste_lieux_seance')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un lieu'})


@club_permission_required('seances_change')
def modifier_lieu_seance(request, lieu_id):
    lieu = get_object_or_404(LieuSeance, pk=lieu_id, club=club_requis(request))
    form = LieuSeanceForm(request.POST or None, instance=lieu)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Lieu modifié.')
        return redirect('club:liste_lieux_seance')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un lieu'})


@club_permission_required('seances_change')
def supprimer_lieu_seance(request, lieu_id):
    lieu = get_object_or_404(LieuSeance, pk=lieu_id, club=club_requis(request))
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
    club = club_requis(request)
    qs = Seance.objects.filter(club=club).select_related(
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
        'saisons': SaisonSportive.objects.filter(club=club).order_by('-date_debut'),
        'activites': Activite.objects.filter(club=club, active=True).order_by('nom'),
        'saison_id': str(saison_id),
        'activite_id': str(activite_id),
        'statut': statut,
    })




def preconditions_declaration_seance(club):
    """Vérifie que les éléments obligatoires existent avant de déclarer une séance."""
    return {
        'clubs': True,
        'saisons': SaisonSportive.objects.filter(club=club).exists(),
        'activites': Activite.objects.filter(club=club, active=True).exists(),
        'lieux_rdv': LieuSeance.objects.filter(club=club, actif=True, type_lieu__in=['rendez_vous', 'mixte']).exists(),
        'lieux_spots': LieuSeance.objects.filter(club=club, actif=True, type_lieu__in=['seance', 'mixte']).exists(),
    }

def declaration_seance_possible(preconditions):
    return all(preconditions.values())

@club_permission_required('seances_change')
def creer_seance(request):
    club = club_requis(request)
    preconditions = preconditions_declaration_seance(club)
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
                seance.club = club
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
        ).prefetch_related('coachs').filter(pk=seance_id, club=club_requis(request)).first()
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
    seance = Seance.objects.prefetch_related('coachs').filter(pk=seance_id, club=club_requis(request)).first()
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
    seance = get_object_or_404(Seance.objects.select_related('activite','saison'), pk=seance_id, club=club_requis(request))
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
    seance = get_object_or_404(Seance, pk=seance_id, club=club_requis(request))
    form = AnnulationSeanceForm(request.POST or None, instance=seance)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False); obj.annulee = True; obj.save(); messages.success(request, 'Séance annulée.'); return redirect('club:liste_seances')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Annuler une séance'})


@club_permission_required('seances_close')
def cloturer_seance(request, seance_id):
    seance = get_object_or_404(Seance, pk=seance_id, club=club_requis(request))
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
        .filter(club=club_requis(request), annulee=False)
        .order_by('-date', '-heure_debut')
    )
    return render(request, 'club/liste_sondages.html', {'seances': qs})


@club_permission_required('sondages_change')
def preparer_sondage_seance(request, seance_id):
    seance = get_object_or_404(
        Seance.objects.select_related('club','saison','activite').prefetch_related('coachs'),
        pk=seance_id,
        club=club_requis(request),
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
    qs = Seance.objects.select_related('club','saison','activite').prefetch_related('coachs').filter(club=club_requis(request), annulee=False).order_by('-date')
    return render(request, 'club/liste_pointage.html', {'seances': qs})


@club_permission_required('pointage')
def pointer_seance(request, seance_id):
    seance = (
        Seance.objects.select_related(
            'club', 'saison', 'activite', 'lieu_rendez_vous_obj', 'lieu_seance_obj'
        ).filter(pk=seance_id, club=club_requis(request)).first()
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
            club=saison.club if saison else get_club_organisation(request),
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
    club = get_club_organisation(request)
    seuil = club.seuil_absence_jours if club else 45
    limite = timezone.localdate() - timedelta(days=seuil)
    adherents = []
    base_adherents = Adherent.objects.filter(club=club, statut='actif') if club else Adherent.objects.none()
    for a in recherche_intelligente_adherents(base_adherents, request.GET.get('q', '')):
        derniere = a.presences.filter(statut='present', seance__annulee=False).order_by('-seance__date').first()
        if not derniere or derniere.seance.date < limite:
            adherents.append({'adherent': a, 'derniere': derniere})
    return render(request, 'club/relances.html', {'lignes': adherents, 'seuil': seuil, 'q': request.GET.get('q', '')})


@club_permission_required('import_contacts')
def import_google_contacts(request):
    """Importe une sélection de contacts Google dans le tenant courant."""
    current_club = club_requis(request)
    phase = request.POST.get('phase') if request.method == 'POST' else None

    if phase == 'preview':
        form = ImportGoogleContactsUploadForm(
            request.POST,
            request.FILES,
            club=current_club,
        )
        if form.is_valid():
            selected_club = form.cleaned_data['club']
            if selected_club.pk != current_club.pk:
                raise PermissionDenied('Association non autorisée.')

            fichier = form.cleaned_data['fichier']
            if fichier.size > MAX_CONTACT_CSV_SIZE:
                messages.error(request, 'Le fichier CSV dépasse la limite de 2 Mo.')
                return render(
                    request,
                    'club/import_google_contacts.html',
                    {'form': form},
                )

            rows = extraire_contacts_google_csv(fichier, selected_club)
            request.session.update({
                'import_contacts_rows': rows,
                'import_contacts_club_id': selected_club.pk,
                'import_contacts_statut': form.cleaned_data['statut'],
            })
            return render(
                request,
                'club/import_google_contacts_preview.html',
                {'rows': rows, 'club': selected_club},
            )

    elif phase == 'confirm':
        rows = request.session.get('import_contacts_rows', [])
        club_id = request.session.get('import_contacts_club_id')
        statut = request.session.get('import_contacts_statut', 'actif')

        if not club_id:
            messages.error(
                request,
                "La session d'import a expiré. Veuillez recommencer l'import.",
            )
            return redirect('club:import_google_contacts')

        selected_club = get_object_or_404(
            Club,
            pk=club_id,
            organization=getattr(request, 'organization', None),
        )
        selected_indexes = set(request.POST.getlist('contacts'))
        crees = ignores = doublons = 0

        with transaction.atomic():
            for row in rows:
                if str(row['index']) not in selected_indexes or not row['valide']:
                    ignores += 1
                    continue

                email = row['email']
                if email and Adherent.objects.filter(
                    club=selected_club,
                    email__iexact=email,
                ).exists():
                    doublons += 1
                    continue

                Adherent.objects.create(
                    club=selected_club,
                    prenom=row['prenom'] or 'Contact',
                    nom=row['nom'] or 'Sans nom',
                    email=email,
                    telephone=row['telephone'],
                    statut=statut,
                )
                crees += 1

        for session_key in (
            'import_contacts_rows',
            'import_contacts_club_id',
            'import_contacts_statut',
        ):
            request.session.pop(session_key, None)

        messages.success(
            request,
            f'Import terminé : {crees} créé(s), {doublons} doublon(s), '
            f'{ignores} ignoré(s).',
        )
        return redirect('club:liste_adherents')

    else:
        form = ImportGoogleContactsUploadForm(
            club=current_club,
            initial={'club': current_club},
        )

    return render(request, 'club/import_google_contacts.html', {'form': form})


@club_permission_required('export_data')
def export_adherents_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="adherents.csv"'
    writer = csv.writer(response); writer.writerow(['nom','prenom','email','telephone','statut'])
    for a in Adherent.objects.filter(club=club_requis(request)).order_by('nom', 'prenom'):
        writer.writerow([securiser_cellule_csv(v) for v in (a.nom, a.prenom, a.email, a.telephone, a.statut)])
    return response


@club_permission_required('export_data')
def export_presences_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="presences.csv"'
    writer = csv.writer(response); writer.writerow(['date','activite','adherent','statut'])
    for p in Presence.objects.filter(seance__club=club_requis(request)).select_related('seance', 'seance__activite', 'adherent').order_by('-seance__date'):
        writer.writerow([securiser_cellule_csv(v) for v in (p.seance.date, p.seance.activite.nom, str(p.adherent), p.statut)])
    return response


@club_permission_required('export_data')
def export_total_application(request):
    """Exporte les données métier du club actif dans un ZIP réimportable."""
    exiger_superutilisateur(request)
    club = club_requis(request)
    objets = objets_application_club(club)

    payload = serializers.serialize('json', objets, indent=2)
    manifest = {
        'application': 'Plateforme de gestion associative',
        'version_export': '10.0',
        'date_export': timezone.now().isoformat(),
        'contenu': 'donnees_metier_du_club_sans_identite_saas',
        'club_id': club.pk,
        'club_nom': club.nom,
        'organization_id': club.organization_id,
        'nombre_objets': len(objets),
        'modeles': [
            f'{model._meta.app_label}.{model.__name__}'
            for model in APPLICATION_MODELS
        ],
    }

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            'manifest.json',
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )
        archive.writestr('donnees_application.json', payload)
    buffer.seek(0)

    response = HttpResponse(buffer.getvalue(), content_type='application/zip')
    nom_fichier = ''.join(
        caractere if caractere.isalnum() else '-'
        for caractere in club.nom.lower()
    ).strip('-') or f'club-{club.pk}'
    filename = (
        f'sauvegarde-{nom_fichier}-'
        f'{timezone.now().strftime("%Y%m%d-%H%M%S")}.zip'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@club_permission_required('reset_app')
def importer_total_application(request):
    """Réimporte une sauvegarde métier du club actif après validation stricte."""
    exiger_superutilisateur(request)
    club = club_requis(request)
    rapport = None

    if request.method == 'POST':
        fichier = request.FILES.get('fichier')
        confirmation = request.POST.get('confirmation', '').strip()

        if confirmation != 'IMPORTER':
            messages.error(
                request,
                'Confirmation incorrecte. Saisissez exactement IMPORTER.',
            )
        elif not fichier:
            messages.error(request, 'Sélectionnez un fichier ZIP de sauvegarde.')
        elif fichier.size > MAX_BACKUP_ZIP_SIZE:
            messages.error(request, 'La sauvegarde ZIP dépasse la limite de 10 Mo.')
        else:
            try:
                contenu = fichier.read(MAX_BACKUP_ZIP_SIZE + 1)
                if len(contenu) > MAX_BACKUP_ZIP_SIZE:
                    raise ValidationError(
                        'La sauvegarde ZIP dépasse la taille autorisée.'
                    )

                with zipfile.ZipFile(io.BytesIO(contenu), 'r') as archive:
                    membres = archive.infolist()
                    if len(membres) > MAX_BACKUP_FILES:
                        raise ValidationError(
                            'La sauvegarde contient trop de fichiers.'
                        )
                    if any(info.flag_bits & 0x1 for info in membres):
                        raise ValidationError(
                            'Les archives chiffrées ne sont pas acceptées.'
                        )
                    if sum(info.file_size for info in membres) > MAX_BACKUP_UNCOMPRESSED_SIZE:
                        raise ValidationError(
                            'La sauvegarde décompressée dépasse 50 Mo.'
                        )

                    noms = {info.filename for info in membres}
                    fichiers_requis = {
                        'manifest.json',
                        'donnees_application.json',
                    }
                    if not fichiers_requis.issubset(noms):
                        raise ValidationError(
                            'La sauvegarde est incomplète : manifest.json ou '
                            'donnees_application.json est absent.'
                        )

                    manifest = json.loads(
                        archive.read('manifest.json').decode('utf-8')
                    )
                    data = archive.read(
                        'donnees_application.json'
                    ).decode('utf-8')

                if manifest.get('club_id') != club.pk:
                    raise ValidationError(
                        'Cette sauvegarde appartient à une autre association.'
                    )
                if manifest.get('organization_id') != club.organization_id:
                    raise ValidationError(
                        'Cette sauvegarde appartient à une autre organisation.'
                    )

                modeles_autorises = {
                    model._meta.label_lower
                    for model in APPLICATION_MODELS
                }
                objets = []
                for objet_deserialise in serializers.deserialize('json', data):
                    nom_modele = objet_deserialise.object._meta.label_lower
                    if nom_modele not in modeles_autorises:
                        raise ValidationError(
                            f'Modèle interdit dans la sauvegarde : {nom_modele}'
                        )
                    objets.append(objet_deserialise)
                    if len(objets) > MAX_BACKUP_OBJECTS:
                        raise ValidationError(
                            'La sauvegarde contient trop d’objets.'
                        )

                nombre_annonce = manifest.get('nombre_objets')
                if nombre_annonce is not None and nombre_annonce != len(objets):
                    raise ValidationError(
                        'Le nombre d’objets ne correspond pas au manifeste.'
                    )

                with transaction.atomic():
                    supprimer_donnees_application(club)
                    for objet_deserialise in objets:
                        objet_deserialise.save()

                rapport = f'{len(objets)} objet(s) réimporté(s).'
                messages.success(
                    request,
                    f'Import du club terminé : {rapport}',
                )
                return redirect('club:tableau_bord')

            except (
                ValidationError,
                zipfile.BadZipFile,
                UnicodeDecodeError,
                json.JSONDecodeError,
                KeyError,
            ) as exc:
                message = (
                    exc.messages[0]
                    if isinstance(exc, ValidationError)
                    else 'Le fichier fourni n’est pas une sauvegarde valide.'
                )
                messages.error(request, message)
            except Exception:
                logger.exception(
                    'Échec inattendu de l’import pour club_id=%s '
                    'utilisateur=%s fichier=%s',
                    club.pk,
                    getattr(request.user, 'pk', None),
                    getattr(fichier, 'name', ''),
                )
                messages.error(
                    request,
                    "L'import a échoué. La transaction a été annulée et les "
                    "données existantes ont été conservées.",
                )

    return render(
        request,
        'club/import_total_application.html',
        {'rapport': rapport, 'club': club},
    )


@club_permission_required('reset_app')
def remise_a_blanc(request):
    """Efface les données métier du seul club actif sans supprimer son espace."""
    exiger_superutilisateur(request)
    club = club_requis(request)

    if request.method == 'POST':
        confirmation = request.POST.get('confirmation', '').strip()
        if confirmation == 'REMETTRE A BLANC':
            suppressions = supprimer_donnees_application(club)
            total = sum(suppressions.values())
            messages.success(
                request,
                f'Données métier de {club.nom} remises à blanc '
                f'({total} suppression(s)). Le club et les accès sont conservés.',
            )
            return redirect('club:tableau_bord')

        messages.error(
            request,
            'Confirmation incorrecte. Saisissez exactement REMETTRE A BLANC.',
        )

    return render(
        request,
        'club/remise_a_blanc.html',
        {'club': club},
    )

# =============================================================================
# V8.4 - Adhésions saisonnières et renouvellements
# =============================================================================

@club_permission_required('inscriptions_view')
def liste_adhesions_saison(request):
    form = AdhesionSaisonFilterForm(request.GET or None, club=club_requis(request))
    club = club_requis(request)
    qs = AdhesionSaison.objects.filter(saison__club=club).select_related('adherent', 'saison', 'adherent__club').order_by('-saison__date_debut', 'adherent__nom', 'adherent__prenom')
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
    form = AdhesionSaisonForm(request.POST or None, recherche_adherent=recherche, club=club_requis(request))
    if request.method == 'POST' and form.is_valid():
        adhesion = form.save()
        messages.success(request, 'Adhésion / réadhésion saisonnière créée.')
        return redirect(f"{reverse('club:liste_adhesions_saison')}?saison={adhesion.saison_id}")
    return render(request, 'club/formulaire_adhesion_saison.html', {'form': form, 'titre': 'Créer une adhésion / réadhésion saisonnière', 'recherche_adherent': recherche})


@club_permission_required('inscriptions_change')
def modifier_adhesion_saison(request, adhesion_id):
    adhesion = get_object_or_404(AdhesionSaison, pk=adhesion_id, saison__club=club_requis(request))
    recherche = request.POST.get('recherche_adherent') or request.GET.get('q', '')
    form = AdhesionSaisonForm(request.POST or None, instance=adhesion, recherche_adherent=recherche, club=club_requis(request))
    if request.method == 'POST' and form.is_valid():
        adhesion = form.save()
        messages.success(request, 'Adhésion saisonnière modifiée. Les prochaines inscriptions d’activités utiliseront cette date par défaut.')
        return redirect(f"{reverse('club:liste_adhesions_saison')}?saison={adhesion.saison_id}")
    return render(request, 'club/formulaire_adhesion_saison.html', {'form': form, 'titre': 'Modifier une adhésion saisonnière', 'recherche_adherent': recherche, 'adhesion': adhesion})


@club_permission_required('inscriptions_change')
def adhesion_groupe_saison(request):
    """Gère les adhésions saisonnières en masse pour le club actif.

    Le formulaire fonctionne en deux étapes :
    1. sélection de la saison, du statut, du profil et de la date proposée ;
    2. sélection des personnes puis enregistrement.

    Tous les paramètres structurants sont retransmis lors de la seconde étape,
    afin d'éviter les validations silencieuses du type « Ce champ est obligatoire ».
    """
    club = club_requis(request)
    donnees_formulaire = request.POST if request.method == 'POST' else request.GET
    form = AdhesionGroupeSaisonChoixForm(
        donnees_formulaire or None,
        club=club,
    )

    saison = None
    adherents = Adherent.objects.none()
    lignes = []
    recherche = (
        request.POST.get('q', '')
        if request.method == 'POST'
        else request.GET.get('q', '')
    ).strip()

    if form.is_valid():
        saison = form.cleaned_data['saison']
        date_defaut = form.cleaned_data['date_adhesion_defaut']
        statut = form.cleaned_data['statut']
        profil = form.cleaned_data['profil']
        inclure_statistiques = form.cleaned_data['inclure_statistiques']

        adherents = recherche_intelligente_adherents(
            Adherent.objects.filter(
                club=club,
                statut__in=['actif', 'invite'],
            ),
            recherche,
        )
        adhesions_existantes = {
            adhesion.adherent_id: adhesion
            for adhesion in AdhesionSaison.objects.filter(
                saison=saison,
                adherent__club=club,
            )
        }

        if request.method == 'POST' and request.POST.get('action') == 'enregistrer':
            selection_ids = {
                int(value)
                for value in request.POST.getlist('adherents')
                if value.isdigit()
            }
            crees = modifies = desactives = dates_corrigees = 0

            with transaction.atomic():
                for adherent in adherents:
                    adhesion = adhesions_existantes.get(adherent.id)

                    if adherent.id in selection_ids:
                        valeur_date = (
                            request.POST.get(f'date_adhesion_{adherent.id}')
                            or date_defaut.isoformat()
                        )
                        try:
                            date_adhesion = date.fromisoformat(valeur_date)
                        except (TypeError, ValueError):
                            date_adhesion = date_defaut
                            dates_corrigees += 1

                        if date_adhesion < saison.date_debut:
                            date_adhesion = saison.date_debut
                            dates_corrigees += 1
                        elif date_adhesion > saison.date_fin:
                            date_adhesion = saison.date_fin
                            dates_corrigees += 1

                        if adhesion is None:
                            AdhesionSaison.objects.create(
                                adherent=adherent,
                                saison=saison,
                                date_adhesion=date_adhesion,
                                statut=statut,
                                profil=profil,
                                inclure_statistiques=inclure_statistiques,
                            )
                            crees += 1
                        else:
                            adhesion.date_adhesion = date_adhesion
                            adhesion.date_fin = None
                            adhesion.statut = statut
                            adhesion.profil = profil
                            adhesion.inclure_statistiques = inclure_statistiques
                            adhesion.save()
                            modifies += 1
                    elif adhesion and adhesion.statut in ('actif', 'invite'):
                        adhesion.statut = 'non_renouvele'
                        adhesion.save(update_fields=['statut', 'date_modification'])
                        desactives += 1

            if dates_corrigees:
                messages.warning(
                    request,
                    f'{dates_corrigees} date(s) ont été ramenées dans les bornes de la saison.',
                )

            messages.success(
                request,
                'Adhésions saisonnières enregistrées : '
                f'{crees} créée(s), {modifies} modifiée(s), '
                f'{desactives} non renouvelée(s).',
            )

            paramètres = (
                f'?saison={saison.pk}'
                f'&date_adhesion_defaut={date_defaut.isoformat()}'
                f'&statut={statut}'
                f'&profil={profil}'
                + ('&inclure_statistiques=on' if inclure_statistiques else '')
            )
            if recherche:
                paramètres += f'&q={recherche}'
            return redirect(
                f"{reverse('club:adhesion_groupe_saison')}{paramètres}"
            )

        for adherent in adherents:
            adhesion = adhesions_existantes.get(adherent.id)
            lignes.append({
                'adherent': adherent,
                'adhesion': adhesion,
                'checked': bool(
                    adhesion and adhesion.statut in ('actif', 'invite')
                ),
                'date_adhesion': (
                    adhesion.date_adhesion if adhesion else date_defaut
                ),
            })

    elif request.method == 'POST':
        messages.error(
            request,
            "L'enregistrement n'a pas été effectué. Corrigez les champs signalés.",
        )

    return render(
        request,
        'club/adhesion_groupe_saison.html',
        {
            'form': form,
            'saison': saison,
            'lignes': lignes,
            'q': recherche,
        },
    )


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
    club = club_requis(request)
    qs = (
        InscriptionActivite.objects.filter(saison__club=club)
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
        writer.writerow([securiser_cellule_csv(v) for v in [
            inscription.saison.nom,
            inscription.activite.nom,
            adherent.nom,
            adherent.prenom,
            adherent.email,
            adherent.telephone,
            adherent.premiere_adhesion_connue or '',
            adhesion.date_adhesion if adhesion else '',
            inscription.date_debut or '',
            inscription.date_fin or '',
            'Oui' if inscription.active else 'Non',
            adhesion.get_statut_display() if adhesion else 'Aucune adhésion saison trouvée',
        ]])
    return response


@club_permission_required('inscriptions_change')
def creer_inscription(request):
    form = InscriptionActiviteGlobalForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Inscription à une activité créée.'); return redirect('club:liste_inscriptions')
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer une inscription à une activité'})


@club_permission_required('inscriptions_change')
def modifier_inscription(request, inscription_id):
    inscription = get_object_or_404(InscriptionActivite, pk=inscription_id, saison__club=club_requis(request))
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
        saison__club=club_requis(request),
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
    current_club = club_requis(request)
    form = InscriptionGroupeActiviteChoixForm(
        request.POST or request.GET or None,
        club=current_club,
    )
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
    club = club_requis(request)
    saison = SaisonSportive.objects.filter(pk=request.GET.get('saison'), club=club).first() or get_saison_active(request)
    activites = list(Activite.objects.filter(club=club, active=True).order_by('nom'))
    adherents = list(recherche_intelligente_adherents(Adherent.objects.filter(club=club, statut__in=['actif', 'invite']), request.GET.get('q', '')))
    inscriptions = set()
    if saison:
        inscriptions = set(InscriptionActivite.objects.filter(saison=saison, active=True).values_list('adherent_id', 'activite_id'))
    lignes = []
    for adherent in adherents:
        lignes.append({'adherent': adherent, 'cases': [{'activite': activite, 'inscrit': (adherent.id, activite.id) in inscriptions} for activite in activites]})
    return render(request, 'club/matrice_inscriptions.html', {'saison': saison, 'saisons': SaisonSportive.objects.filter(club=club).order_by('-date_debut'), 'activites': activites, 'lignes': lignes})


# =============================================================================
# V7.6 - Conseil d'administration avec fonctions multiples
# =============================================================================

@club_permission_required('conseil_view')
def liste_conseil(request):
    club = club_requis(request)
    saison = SaisonSportive.objects.filter(pk=request.GET.get('saison'), club=club).first() or get_saison_active(request)
    recherche = (request.GET.get('q') or '').strip()
    membres = (
        MembreConseilAdministration.objects.filter(saison__club=club)
        .select_related('adherent', 'saison')
        .prefetch_related('fonctions')
        .annotate(ordre_fonction=Coalesce(Min('fonctions__ordre_affichage'), Value(999), output_field=IntegerField()))
        .order_by('ordre_fonction', 'adherent__nom', 'adherent__prenom', 'adherent__email')
    )
    if saison:
        membres = membres.filter(saison=saison)
    membres = recherche_intelligente_conseil(membres, recherche)
    fonctions = FonctionConseilAdministration.objects.order_by('ordre_affichage', 'nom')
    adherents_qs = Adherent.objects.filter(club=club, statut__in=['actif', 'invite']).order_by('nom', 'prenom', 'email')
    if saison:
        adherents_qs = adherents_qs.filter(club=saison.club)
    return render(request, 'club/liste_conseil.html', {
        'membres': membres,
        'saison': saison,
        'saisons': SaisonSportive.objects.filter(club=club).order_by('-date_debut'),
        'fonctions': fonctions,
        'recherche': recherche,
        'adherents_disponibles_count': adherents_qs.count(),
        'fonctions_actives_count': FonctionConseilAdministration.objects.filter(active=True).count(),
        'saisons_count': SaisonSportive.objects.filter(club=club).count(),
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
    saison = SaisonSportive.objects.filter(pk=request.POST.get('saison') or request.GET.get('saison')).first() or get_saison_active(request)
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
    club = club_requis(request)
    evenements = EvenementClub.objects.filter(club=club).select_related('club','saison').annotate(
        nb_oui=Count('reponses', filter=Q(reponses__reponse='oui')),
        nb_non=Count('reponses', filter=Q(reponses__reponse='non')),
        nb_attente=Count('reponses', filter=Q(reponses__reponse='en_attente')),
    ).order_by('-date_debut')
    return render(request, 'club/liste_evenements.html', {'evenements': evenements})


@club_permission_required('evenements_change')
def creer_evenement(request):
    form = EvenementClubForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        evenement = form.save(commit=False)
        evenement.club = club_requis(request)
        evenement.save()
        messages.success(request, 'Événement créé.')
        return redirect('club:detail_evenement', evenement.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Créer un événement club'})


@club_permission_required('evenements_view')
def detail_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub.objects.select_related('club','saison'), pk=evenement_id, club=club_requis(request))
    reponses = evenement.reponses.select_related('adherent').prefetch_related('accompagnants').order_by('adherent__nom', 'nom_externe')
    return render(request, 'club/detail_evenement.html', {'evenement': evenement, 'reponses': reponses})


@club_permission_required('evenements_change')
def modifier_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub, pk=evenement_id, club=club_requis(request))
    form = EvenementClubForm(request.POST or None, instance=evenement)
    if request.method == 'POST' and form.is_valid():
        form.save(); messages.success(request, 'Événement modifié.'); return redirect('club:detail_evenement', evenement.id)
    return render(request, 'club/formulaire.html', {'form': form, 'titre': 'Modifier un événement club'})


@club_permission_required('evenements_change')
def inviter_adherents_evenement(request, evenement_id):
    evenement = get_object_or_404(EvenementClub, pk=evenement_id, club=club_requis(request))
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
    evenement = get_object_or_404(EvenementClub, pk=evenement_id, club=club_requis(request))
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
# Manifestations et bénévoles
# =============================================================================

@club_permission_required("course_nature_view")
def liste_manifestations(request):
    club = club_requis(request)
    manifestations = (
        Manifestation.objects
        .filter(club=club)
        .select_related("club", "saison")
        .annotate(
            nb_benevoles=Count(
                "benevoles",
                filter=Q(benevoles__disponibilite="oui"),
            )
        )
        .order_by("-date", "nom")
    )
    return render(
        request,
        "club/liste_courses_nature.html",
        {
            "manifestations": manifestations,
            "courses": manifestations,
        },
    )


@club_permission_required("course_nature_change")
def creer_manifestation(request):
    club = club_requis(request)
    form = ManifestationForm(
        request.POST or None,
        club=club,
        initial={"club": club},
    )
    if request.method == "POST" and form.is_valid():
        manifestation = form.save(commit=False)
        manifestation.club = club
        manifestation.save()
        messages.success(request, "Manifestation créée.")
        return redirect(
            "club:detail_course_nature",
            manifestation.id,
        )
    return render(
        request,
        "club/formulaire.html",
        {
            "form": form,
            "titre": "Créer une manifestation",
        },
    )


@club_permission_required("course_nature_view")
def detail_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation.objects.select_related("club", "saison"),
        pk=manifestation_id,
        club=club_requis(request),
    )
    services = (
        manifestation.services
        .annotate(
            nb_oui=Count(
                "benevoles",
                filter=Q(benevoles__disponibilite="oui"),
            )
        )
        .order_by("ordre_affichage", "type_service")
    )
    benevoles = (
        manifestation.benevoles
        .select_related("service", "adherent")
        .order_by("service__ordre_affichage", "nom", "prenom")
    )
    return render(
        request,
        "club/detail_course_nature.html",
        {
            "manifestation": manifestation,
            "course": manifestation,
            "services": services,
            "benevoles": benevoles,
        },
    )


@club_permission_required("course_nature_change")
def modifier_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation,
        pk=manifestation_id,
        club=club_requis(request),
    )
    form = ManifestationForm(
        request.POST or None,
        instance=manifestation,
        club=manifestation.club,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Manifestation modifiée.")
        return redirect(
            "club:detail_course_nature",
            manifestation.id,
        )
    return render(
        request,
        "club/formulaire.html",
        {
            "form": form,
            "titre": "Modifier une manifestation",
        },
    )


@club_permission_required("course_nature_change")
def creer_services_defaut_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation,
        pk=manifestation_id,
        club=club_requis(request),
    )
    if request.method == "POST":
        services_defaut = [
            ("accueil", "Accueil", 4),
            ("inscriptions", "Inscriptions / remise de documents", 4),
            ("securite", "Sécurité", 8),
            ("restauration", "Restauration", 6),
            ("logistique", "Logistique", 6),
            ("communication", "Communication", 3),
            ("installation", "Installation", 6),
            ("demontage", "Démontage / rangement", 6),
        ]
        for ordre, (type_service, nom, capacite) in enumerate(
            services_defaut,
            start=1,
        ):
            ServiceManifestation.objects.get_or_create(
                manifestation=manifestation,
                type_service=type_service,
                defaults={
                    "nom": nom,
                    "capacite_souhaitee": capacite,
                    "ordre_affichage": ordre,
                },
            )
        messages.success(
            request,
            "Les services par défaut ont été créés ou existaient déjà.",
        )
    return redirect(
        "club:detail_course_nature",
        manifestation.id,
    )


@club_permission_required("course_nature_change")
def ajouter_service_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation,
        pk=manifestation_id,
        club=club_requis(request),
    )
    form = ServiceManifestationForm(
        request.POST or None,
        manifestation=manifestation,
        club=manifestation.club,
    )
    if request.method == "POST" and form.is_valid():
        service = form.save()
        messages.success(request, "Service ajouté.")
        return redirect(
            "club:detail_course_nature",
            service.manifestation_id,
        )
    return render(
        request,
        "club/formulaire.html",
        {
            "form": form,
            "titre": "Ajouter un service",
        },
    )


@club_permission_required("course_nature_change")
def ajouter_benevole_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation,
        pk=manifestation_id,
        club=club_requis(request),
    )
    form = BenevoleManifestationForm(
        request.POST or None,
        manifestation=manifestation,
        club=manifestation.club,
    )
    if request.method == "POST" and form.is_valid():
        benevole = form.save()
        messages.success(request, "Bénévole ajouté.")
        return redirect(
            "club:detail_course_nature",
            benevole.manifestation_id,
        )
    return render(
        request,
        "club/formulaire.html",
        {
            "form": form,
            "titre": "Ajouter un bénévole",
        },
    )


@club_permission_required("course_nature_change")
def inviter_adherents_manifestation(request, manifestation_id):
    manifestation = get_object_or_404(
        Manifestation,
        pk=manifestation_id,
        club=club_requis(request),
    )
    if request.method == "POST":
        crees = 0
        adherents = recherche_intelligente_adherents(
            Adherent.objects.filter(
                club=manifestation.club,
                statut__in=["actif", "invite"],
            ),
            "",
        )
        with transaction.atomic():
            for adherent in adherents:
                _, created = BenevoleManifestation.objects.get_or_create(
                    manifestation=manifestation,
                    adherent=adherent,
                )
                if created:
                    crees += 1
        messages.success(
            request,
            f"{crees} bénévole(s) adhérent(s) préparé(s). "
            "Les liens sécurisés sont disponibles dans le détail "
            "de la manifestation.",
        )
    return redirect(
        "club:detail_course_nature",
        manifestation.id,
    )


def repondre_benevolat_manifestation(request, token):
    benevole = get_object_or_404(
        BenevoleManifestation.objects.select_related(
            "manifestation",
            "service",
            "adherent",
        ),
        token=token,
    )
    form = BenevoleManifestationPublicForm(
        request.POST or None,
        instance=benevole,
        manifestation=benevole.manifestation,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(
            request,
            "Votre réponse bénévole a été enregistrée.",
        )
        return render(
            request,
            "club/reponse_publique_ok.html",
            {
                "titre": "Réponse enregistrée",
                "message": "Merci pour votre retour.",
            },
        )
    return render(
        request,
        "club/repondre_benevolat_course.html",
        {
            "form": form,
            "benevole": benevole,
            "manifestation": benevole.manifestation,
            "course": benevole.manifestation,
        },
    )


# ---------------------------------------------------------------------------
# Alias temporaires pour les URLs et templates historiques
# ---------------------------------------------------------------------------
liste_courses_nature = liste_manifestations
creer_course_nature = creer_manifestation


def detail_course_nature(request, course_id):
    return detail_manifestation(request, course_id)


def modifier_course_nature(request, course_id):
    return modifier_manifestation(request, course_id)


def creer_services_defaut_course(request, course_id):
    return creer_services_defaut_manifestation(request, course_id)


def ajouter_service_course(request, course_id):
    return ajouter_service_manifestation(request, course_id)


def ajouter_benevole_course(request, course_id):
    return ajouter_benevole_manifestation(request, course_id)


def inviter_adherents_course(request, course_id):
    return inviter_adherents_manifestation(request, course_id)


repondre_benevolat_course = repondre_benevolat_manifestation