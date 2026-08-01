"""
Middleware de résolution de l'organisation courante.
"""

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import resolve, Resolver404

from .models import Organization, OrganizationMembership


class CurrentOrganizationMiddleware:
    """
    Détermine l'organisation active de l'utilisateur connecté.

    Expose :
      - request.organization
      - request.organization_membership

    Redirige un superutilisateur vers l'assistant d'installation lorsque
    la plateforme ne contient encore aucune organisation.
    """

    EXEMPT_URL_NAMES = {
        "bootstrap:bienvenue",
        "bootstrap:organisation",
        "bootstrap:club",
        "bootstrap:termine",
        "admin:login",
        "admin:logout",
    }

    EXEMPT_PATH_PREFIXES = (
        "/setup/",
        "/admin/",
        "/static/",
        "/media/",
        "/r/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organization = None
        request.organization_membership = None

        user = getattr(request, "user", None)

        if not user or not user.is_authenticated:
            return self.get_response(request)

        if (
            user.is_superuser
            and not Organization.objects.exists()
            and not self._request_is_exempt(request)
        ):
            return redirect("bootstrap:bienvenue")

        memberships = (
            OrganizationMembership.objects
            .select_related(
                "organization",
                "organization__legacy_club",
            )
            .filter(
                user=user,
                is_active=True,
                organization__is_active=True,
            )
            .order_by("joined_at", "id")
        )

        count = memberships.count()

        if count > 1:
            raise PermissionDenied(
                "Plusieurs organisations actives sont associées à ce compte."
            )

        membership = memberships.first()

        if membership:
            request.organization = membership.organization
            request.organization_membership = membership

        return self.get_response(request)

    def _request_is_exempt(self, request):
        if request.path.startswith(self.EXEMPT_PATH_PREFIXES):
            return True

        try:
            match = resolve(request.path_info)
        except Resolver404:
            return False

        return match.view_name in self.EXEMPT_URL_NAMES