from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from .forms import ClubSetupForm, OrganizationSetupForm
from .services import (
    initialiser_plateforme,
    plateforme_initialisee,
    verifier_utilisateur_bootstrap,
)


SESSION_ORGANIZATION_DATA = "bootstrap_organization_data"
SESSION_CLUB_DATA = "bootstrap_club_data"
SESSION_COMPLETED = "bootstrap_completed"
SESSION_ORGANIZATION_ID = "bootstrap_organization_id"

TOTAL_ETAPES = 5


def _interdire_si_initialisee() -> None:
    if plateforme_initialisee():
        raise PermissionDenied(
            "La plateforme est déjà initialisée."
        )


def _nettoyer_session_bootstrap(request) -> None:
    for key in (
        SESSION_ORGANIZATION_DATA,
        SESSION_CLUB_DATA,
        SESSION_COMPLETED,
        SESSION_ORGANIZATION_ID,
    ):
        request.session.pop(key, None)

    request.session.modified = True


def _serializer_form_data(cleaned_data: dict) -> dict:
    """
    Convertit les données validées en valeurs compatibles avec la session.

    Les formulaires actuels utilisent uniquement des chaînes, booléens et
    entiers. Cette fonction garde une frontière explicite avant stockage.
    """
    return {
        key: value
        for key, value in cleaned_data.items()
    }


@login_required
@never_cache
def bienvenue(request):
    verifier_utilisateur_bootstrap(request.user)

    if plateforme_initialisee():
        return redirect("club:tableau_bord")

    if request.method == "POST":
        _nettoyer_session_bootstrap(request)
        return redirect("bootstrap:organisation")

    return render(
        request,
        "bootstrap/bienvenue.html",
        {
            "etape": 1,
            "total_etapes": TOTAL_ETAPES,
            "progression": 20,
        },
    )


@login_required
@never_cache
def organisation(request):
    verifier_utilisateur_bootstrap(request.user)
    _interdire_si_initialisee()

    initial_data = request.session.get(
        SESSION_ORGANIZATION_DATA,
        {},
    )

    form = OrganizationSetupForm(
        request.POST or None,
        initial=initial_data,
    )

    if request.method == "POST" and form.is_valid():
        request.session[SESSION_ORGANIZATION_DATA] = (
            _serializer_form_data(form.cleaned_data)
        )
        request.session.modified = True
        return redirect("bootstrap:club")

    return render(
        request,
        "bootstrap/organisation.html",
        {
            "form": form,
            "etape": 2,
            "total_etapes": TOTAL_ETAPES,
            "progression": 40,
        },
    )


@login_required
@never_cache
def club(request):
    verifier_utilisateur_bootstrap(request.user)
    _interdire_si_initialisee()

    organization_data = request.session.get(
        SESSION_ORGANIZATION_DATA
    )

    if not organization_data:
        messages.warning(
            request,
            "Commencez par renseigner l'organisation.",
        )
        return redirect("bootstrap:organisation")

    initial_data = request.session.get(
        SESSION_CLUB_DATA,
        {},
    )

    if not initial_data:
        initial_data = {
            "nom": organization_data.get("name", ""),
            "ville": organization_data.get("city", ""),
            "pays": organization_data.get("country", "France"),
            "email": organization_data.get("email", ""),
            "telephone": organization_data.get("phone", ""),
            "site_web": organization_data.get("website", ""),
            "numero_association": organization_data.get(
                "registration_number",
                "",
            ),
            "adresse": organization_data.get("address", ""),
            "complement_adresse": organization_data.get(
                "address_complement",
                "",
            ),
            "code_postal": organization_data.get(
                "postal_code",
                "",
            ),
        }

    form = ClubSetupForm(
        request.POST or None,
        initial=initial_data,
    )

    if request.method == "POST" and form.is_valid():
        request.session[SESSION_CLUB_DATA] = (
            _serializer_form_data(form.cleaned_data)
        )
        request.session.modified = True
        return redirect("bootstrap:confirmation")

    return render(
        request,
        "bootstrap/club.html",
        {
            "form": form,
            "organization_name": organization_data.get(
                "name",
                "",
            ),
            "etape": 3,
            "total_etapes": TOTAL_ETAPES,
            "progression": 60,
        },
    )


@login_required
@never_cache
def confirmation(request):
    verifier_utilisateur_bootstrap(request.user)
    _interdire_si_initialisee()

    organization_data = request.session.get(
        SESSION_ORGANIZATION_DATA
    )
    club_data = request.session.get(
        SESSION_CLUB_DATA
    )

    if not organization_data:
        messages.warning(
            request,
            "Les informations de l'organisation sont manquantes.",
        )
        return redirect("bootstrap:organisation")

    if not club_data:
        messages.warning(
            request,
            "Les informations du club sont manquantes.",
        )
        return redirect("bootstrap:club")

    organization_form = OrganizationSetupForm(
        organization_data
    )
    club_form = ClubSetupForm(
        club_data
    )

    if request.method == "POST":
        if organization_form.is_valid() and club_form.is_valid():
            try:
                result = initialiser_plateforme(
                    user=request.user,
                    organization_form=organization_form,
                    club_form=club_form,
                )
            except ValidationError as exc:
                message = (
                    exc.messages[0]
                    if getattr(exc, "messages", None)
                    else str(exc)
                )
                messages.error(request, message)
            else:
                request.session.pop(
                    SESSION_ORGANIZATION_DATA,
                    None,
                )
                request.session.pop(
                    SESSION_CLUB_DATA,
                    None,
                )
                request.session[SESSION_COMPLETED] = True
                request.session[SESSION_ORGANIZATION_ID] = (
                    result.organization.pk
                )
                request.session.modified = True

                messages.success(
                    request,
                    "La plateforme a été initialisée avec succès.",
                )
                return redirect("bootstrap:termine")

    return render(
        request,
        "bootstrap/confirmation.html",
        {
            "organization_data": organization_data,
            "club_data": club_data,
            "etape": 4,
            "total_etapes": TOTAL_ETAPES,
            "progression": 80,
        },
    )


@login_required
@never_cache
def termine(request):
    verifier_utilisateur_bootstrap(request.user)

    if not plateforme_initialisee():
        return redirect("bootstrap:bienvenue")

    if not request.session.get(SESSION_COMPLETED):
        return redirect("club:tableau_bord")

    return render(
        request,
        "bootstrap/termine.html",
        {
            "etape": 5,
            "total_etapes": TOTAL_ETAPES,
            "progression": 100,
        },
    )