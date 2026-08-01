"""
Administration Django de l'application club.

Ce module applique une isolation multi-tenant stricte : hors superutilisateur,
chaque administrateur ne peut consulter et manipuler que les objets rattachés
au club de son organisation courante.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Model, QuerySet
from django.http import HttpRequest

from .models import (
    AccompagnantEvenement,
    Activite,
    Adherent,
    AdhesionSaison,
    BenevoleManifestation,
    Club,
    Manifestation,
    EvenementClub,
    FonctionConseilAdministration,
    ConfigurationGouvernance,
    SiegeConseilAdministration,
    InscriptionActivite,
    LieuSeance,
    MembreConseilAdministration,
    Presence,
    ReponseEvenement,
    ReponseSondageSeance,
    SaisonSportive,
    Seance,
    ServiceManifestation,
)


admin.site.site_header = f"Administration — {settings.PLATFORM_NAME}"
admin.site.site_title = settings.PLATFORM_NAME
admin.site.index_title = "Gestion de la plateforme"


def get_club_organisation(request: HttpRequest) -> Club | None:
    """
    Retourne le club associé à l'organisation courante.

    Le middleware SaaS doit avoir placé l'organisation active dans
    ``request.organization``. Les superutilisateurs ne sont pas limités à un
    club et sont traités directement dans les mixins.
    """
    organization = getattr(request, "organization", None)
    if organization is None:
        return None

    return getattr(organization, "legacy_club", None)


class TenantQuerysetMixin:
    """Fonctions communes de résolution et de filtrage par club."""

    tenant_lookup: str | None = None
    direct_club_field: str | None = None

    def get_tenant_club(self, request: HttpRequest) -> Club | None:
        if request.user.is_superuser:
            return None
        return get_club_organisation(request)

    @staticmethod
    def _tenant_queryset_for_model(
        model: type[Model],
        club: Club | None,
    ) -> QuerySet:
        queryset = model._default_manager.all()

        if club is None:
            return queryset.none()

        lookup_by_model: dict[type[Model], dict[str, Any]] = {
            Club: {"pk": club.pk},
            SaisonSportive: {"club": club},
            Activite: {"club": club},
            LieuSeance: {"club": club},
            Adherent: {"club": club},
            AdhesionSaison: {"saison__club": club},
            InscriptionActivite: {"saison__club": club},
            Seance: {"club": club},
            Presence: {"seance__club": club},
            MembreConseilAdministration: {"saison__club": club},
            EvenementClub: {"club": club},
            ReponseEvenement: {"evenement__club": club},
            AccompagnantEvenement: {
                "reponse__evenement__club": club,
            },
            Manifestation: {"club": club},
            ServiceManifestation: {"manifestation__club": club},
            BenevoleManifestation: {"manifestation__club": club},
            ReponseSondageSeance: {"seance__club": club},
        }

        filters = lookup_by_model.get(model)
        if filters is None:
            # FonctionConseilAdministration reste un référentiel global.
            return queryset

        return queryset.filter(**filters).distinct()

    def object_belongs_to_tenant(
        self,
        request: HttpRequest,
        obj: Model | None,
    ) -> bool:
        """Vérifie l'appartenance d'un objet au club courant."""
        if obj is None or request.user.is_superuser:
            return True

        club = self.get_tenant_club(request)
        if club is None:
            return False

        queryset = self._tenant_queryset_for_model(type(obj), club)
        return queryset.filter(pk=obj.pk).exists()


class TenantAdminMixin(TenantQuerysetMixin):
    """Isolation des données dans l'administration Django."""

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        queryset = super().get_queryset(request)

        if request.user.is_superuser:
            return queryset

        club = self.get_tenant_club(request)
        if club is None:
            return queryset.none()

        if self.tenant_lookup:
            return queryset.filter(
                **{self.tenant_lookup: club}
            ).distinct()

        return self._tenant_queryset_for_model(
            self.model,
            club,
        )

    def get_list_filter(self, request: HttpRequest):
        filters = list(super().get_list_filter(request))

        if request.user.is_superuser:
            return filters

        return [
            item
            for item in filters
            if not (
                item == "club"
                or (
                    isinstance(item, (tuple, list))
                    and item
                    and item[0] == "club"
                )
            )
        ]

    def formfield_for_foreignkey(
        self,
        db_field,
        request: HttpRequest,
        **kwargs,
    ):
        if not request.user.is_superuser:
            club = self.get_tenant_club(request)
            kwargs["queryset"] = self._tenant_queryset_for_model(
                db_field.remote_field.model,
                club,
            )

        return super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

    def formfield_for_manytomany(
        self,
        db_field,
        request: HttpRequest,
        **kwargs,
    ):
        if not request.user.is_superuser:
            club = self.get_tenant_club(request)
            kwargs["queryset"] = self._tenant_queryset_for_model(
                db_field.remote_field.model,
                club,
            )

        return super().formfield_for_manytomany(
            db_field,
            request,
            **kwargs,
        )

    def get_exclude(self, request: HttpRequest, obj=None):
        excluded = list(super().get_exclude(request, obj) or [])

        if (
            not request.user.is_superuser
            and self.direct_club_field
            and self.direct_club_field not in excluded
        ):
            excluded.append(self.direct_club_field)

        return excluded

    def save_model(
        self,
        request: HttpRequest,
        obj: Model,
        form,
        change: bool,
    ) -> None:
        if not request.user.is_superuser and self.direct_club_field:
            club = self.get_tenant_club(request)
            if club is None:
                raise PermissionDenied(
                    "Aucune association n'est associée à cette organisation."
                )
            setattr(obj, self.direct_club_field, club)

        if change and not self.object_belongs_to_tenant(request, obj):
            raise PermissionDenied(
                "Cet objet n'appartient pas à votre association."
            )

        super().save_model(request, obj, form, change)

    def delete_model(
        self,
        request: HttpRequest,
        obj: Model,
    ) -> None:
        if not self.object_belongs_to_tenant(request, obj):
            raise PermissionDenied(
                "Cet objet n'appartient pas à votre association."
            )
        super().delete_model(request, obj)

    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        if not request.user.is_superuser:
            club = self.get_tenant_club(request)
            allowed_queryset = self._tenant_queryset_for_model(
                self.model,
                club,
            )
            unauthorized = queryset.exclude(
                pk__in=allowed_queryset.values("pk")
            ).exists()

            if unauthorized:
                raise PermissionDenied(
                    "La sélection contient des objets appartenant "
                    "à une autre association."
                )

        super().delete_queryset(request, queryset)

    def has_view_permission(
        self,
        request: HttpRequest,
        obj: Model | None = None,
    ) -> bool:
        if not super().has_view_permission(request, obj):
            return False
        return self.object_belongs_to_tenant(request, obj)

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: Model | None = None,
    ) -> bool:
        if not super().has_change_permission(request, obj):
            return False
        return self.object_belongs_to_tenant(request, obj)

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Model | None = None,
    ) -> bool:
        if not super().has_delete_permission(request, obj):
            return False
        return self.object_belongs_to_tenant(request, obj)


class TenantInlineMixin(TenantQuerysetMixin):
    """Filtrage des objets proposés et édités dans les formulaires inline."""

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        queryset = super().get_queryset(request)

        if request.user.is_superuser:
            return queryset

        club = self.get_tenant_club(request)
        return self._tenant_queryset_for_model(
            self.model,
            club,
        )

    def formfield_for_foreignkey(
        self,
        db_field,
        request: HttpRequest,
        **kwargs,
    ):
        if not request.user.is_superuser:
            club = self.get_tenant_club(request)
            kwargs["queryset"] = self._tenant_queryset_for_model(
                db_field.remote_field.model,
                club,
            )

        return super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

    def formfield_for_manytomany(
        self,
        db_field,
        request: HttpRequest,
        **kwargs,
    ):
        if not request.user.is_superuser:
            club = self.get_tenant_club(request)
            kwargs["queryset"] = self._tenant_queryset_for_model(
                db_field.remote_field.model,
                club,
            )

        return super().formfield_for_manytomany(
            db_field,
            request,
            **kwargs,
        )


@admin.register(Club)
class ClubAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "pk"

    list_display = (
        "nom",
        "ville",
        "email",
        "telephone",
        "actif",
    )
    search_fields = ("nom", "sigle", "ville", "email")
    list_filter = ("actif", "ville", "pays")

    def get_readonly_fields(self, request: HttpRequest, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.append("organization")
        return readonly

    def has_add_permission(self, request: HttpRequest) -> bool:
        if request.user.is_superuser:
            return super().has_add_permission(request)
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj=None,
    ) -> bool:
        if not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(SaisonSportive)
class SaisonSportiveAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "nom",
        "club",
        "date_debut",
        "date_fin",
        "active",
        "cloturee",
    )
    list_filter = ("club", "active", "cloturee")
    search_fields = ("nom", "club__nom")


@admin.register(Activite)
class ActiviteAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = ("nom", "club", "active")
    search_fields = ("nom", "club__nom")
    list_filter = ("club", "active")


class AdhesionSaisonInline(TenantInlineMixin, admin.TabularInline):
    model = AdhesionSaison
    extra = 0
    autocomplete_fields = ("saison",)


class InscriptionActiviteInline(TenantInlineMixin, admin.TabularInline):
    model = InscriptionActivite
    extra = 0
    autocomplete_fields = ("activite", "saison")


@admin.register(LieuSeance)
class LieuSeanceAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "nom",
        "club",
        "type_lieu",
        "commune",
        "actif",
    )
    search_fields = (
        "nom",
        "club__nom",
        "commune",
        "adresse",
        "precisions",
    )
    list_filter = ("club", "type_lieu", "actif", "commune")


@admin.register(Adherent)
class AdherentAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "nom",
        "prenom",
        "club",
        "email",
        "telephone",
        "statut",
    )
    search_fields = ("nom", "prenom", "email", "telephone")
    list_filter = ("club", "statut")
    inlines = [AdhesionSaisonInline, InscriptionActiviteInline]


@admin.register(AdhesionSaison)
class AdhesionSaisonAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "saison__club"

    list_display = (
        "adherent",
        "saison",
        "date_adhesion",
        "date_fin",
        "statut",
    )
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "adherent__email",
        "saison__nom",
    )
    list_filter = ("saison", "statut")
    autocomplete_fields = ("adherent", "saison")


@admin.register(InscriptionActivite)
class InscriptionActiviteAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "saison__club"

    list_display = (
        "adherent",
        "activite",
        "saison",
        "date_debut",
        "date_fin",
        "active",
    )
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "activite__nom",
        "saison__nom",
    )
    list_filter = ("activite", "saison", "active")
    autocomplete_fields = ("adherent", "activite", "saison")


class PresenceInline(TenantInlineMixin, admin.TabularInline):
    model = Presence
    extra = 0
    autocomplete_fields = ("adherent",)


@admin.register(Seance)
class SeanceAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "date",
        "heure_debut",
        "activite",
        "saison",
        "club",
        "lieu_rendez_vous",
        "lieu_seance",
        "pique_nique_possible",
        "annulee",
        "cloturee",
    )
    search_fields = (
        "lieu",
        "lieu_rendez_vous",
        "lieu_seance",
        "lieu_rendez_vous_obj__nom",
        "lieu_seance_obj__nom",
        "precisions_lieu",
        "activite__nom",
        "saison__nom",
    )
    list_filter = (
        "club",
        "saison",
        "activite",
        "annulee",
        "cloturee",
    )
    filter_horizontal = ("coachs",)
    autocomplete_fields = (
        "lieu_rendez_vous_obj",
        "lieu_seance_obj",
    )
    inlines = [PresenceInline]


@admin.register(Presence)
class PresenceAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "seance__club"

    list_display = (
        "seance",
        "adherent",
        "statut",
        "date_pointage",
    )
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "seance__activite__nom",
    )
    list_filter = (
        "statut",
        "seance__saison",
        "seance__activite",
    )
    autocomplete_fields = ("seance", "adherent")


@admin.register(FonctionConseilAdministration)
class FonctionConseilAdministrationAdmin(
    TenantAdminMixin,
    admin.ModelAdmin,
):
    list_display = ("nom", "active", "ordre_affichage")
    search_fields = ("nom", "description")
    list_filter = ("active",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return request.user.is_superuser

    def has_change_permission(
        self,
        request: HttpRequest,
        obj=None,
    ) -> bool:
        return request.user.is_superuser

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj=None,
    ) -> bool:
        return request.user.is_superuser


@admin.register(ConfigurationGouvernance)
class ConfigurationGouvernanceAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"
    list_display = ("club", "mode_renouvellement", "gestion_sieges", "cooptation_autorisee", "ratification_cooptation_obligatoire", "actif")
    list_filter = ("mode_renouvellement", "gestion_sieges", "cooptation_autorisee", "actif")


@admin.register(SiegeConseilAdministration)
class SiegeConseilAdministrationAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"
    list_display = ("reference", "libelle", "club", "groupe_renouvellement", "date_fin_mandat", "actif")
    list_filter = ("club", "actif", "groupe_renouvellement")
    search_fields = ("reference", "libelle")


@admin.register(MembreConseilAdministration)
class MembreConseilAdministrationAdmin(
    TenantAdminMixin,
    admin.ModelAdmin,
):
    tenant_lookup = "saison__club"

    list_display = (
        "adherent",
        "saison",
        "statut_mandat",
        "mode_entree",
        "tiers_sortant",
        "statut_ratification",
        "a_valider_ag",
        "actif",
        "ordre_affichage",
        "fonctions_admin",
    )
    list_filter = (
        "saison",
        "actif",
        "statut_mandat",
        "mode_entree",
        "tiers_sortant",
        "statut_ratification",
        "a_valider_ag",
        "fonctions",
    )
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "adherent__email",
        "fonctions__nom",
    )
    autocomplete_fields = ("adherent", "saison")
    filter_horizontal = ("fonctions",)

    @admin.display(description="Fonctions")
    def fonctions_admin(self, obj):
        return obj.fonctions_lisibles


class AccompagnantEvenementInline(
    TenantInlineMixin,
    admin.TabularInline,
):
    model = AccompagnantEvenement
    extra = 0


@admin.register(EvenementClub)
class EvenementClubAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "titre",
        "type_evenement",
        "club",
        "saison",
        "date_debut",
        "actif",
    )
    list_filter = (
        "club",
        "saison",
        "type_evenement",
        "actif",
    )
    search_fields = ("titre", "description", "lieu")
    autocomplete_fields = ("saison",)


@admin.register(ReponseEvenement)
class ReponseEvenementAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "evenement__club"

    list_display = (
        "evenement",
        "personne_affichee",
        "reponse",
        "date_reponse",
    )
    list_filter = ("evenement", "reponse")
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "prenom_externe",
        "nom_externe",
        "email",
    )
    autocomplete_fields = ("evenement", "adherent")
    readonly_fields = (
        "token",
        "date_creation",
        "date_reponse",
    )
    inlines = [AccompagnantEvenementInline]


@admin.register(Manifestation)
class ManifestationAdmin(TenantAdminMixin, admin.ModelAdmin):
    tenant_lookup = "club"
    direct_club_field = "club"

    list_display = (
        "nom",
        "type_manifestation",
        "date",
        "club",
        "saison",
        "active",
    )
    list_filter = (
        "club",
        "saison",
        "type_manifestation",
        "active",
    )
    search_fields = (
        "nom",
        "lieu",
        "description",
    )
    autocomplete_fields = ("saison",)
    date_hierarchy = "date"


@admin.register(ServiceManifestation)
class ServiceManifestationAdmin(
    TenantAdminMixin,
    admin.ModelAdmin,
):
    tenant_lookup = "manifestation__club"

    list_display = (
        "manifestation",
        "type_service",
        "nom",
        "capacite_souhaitee",
        "ordre_affichage",
    )
    list_filter = (
        "manifestation",
        "type_service",
    )
    search_fields = (
        "nom",
        "description",
        "manifestation__nom",
    )
    autocomplete_fields = ("manifestation",)


@admin.register(BenevoleManifestation)
class BenevoleManifestationAdmin(
    TenantAdminMixin,
    admin.ModelAdmin,
):
    tenant_lookup = "manifestation__club"

    list_display = (
        "manifestation",
        "personne_affichee",
        "service",
        "disponibilite",
        "participe_repas",
        "taille_tshirt",
    )
    list_filter = (
        "manifestation",
        "service",
        "disponibilite",
        "source",
        "participe_repas",
        "taille_tshirt",
    )
    search_fields = (
        "manifestation__nom",
        "adherent__nom",
        "adherent__prenom",
        "prenom",
        "nom",
        "email",
        "telephone",
    )
    autocomplete_fields = (
        "manifestation",
        "service",
        "adherent",
    )
    readonly_fields = (
        "token",
        "date_creation",
        "date_reponse",
    )


@admin.register(ReponseSondageSeance)
class ReponseSondageSeanceAdmin(
    TenantAdminMixin,
    admin.ModelAdmin,
):
    tenant_lookup = "seance__club"

    list_display = (
        "seance",
        "adherent",
        "reponse",
        "covoiturage",
        "participe_pique_nique",
        "date_reponse",
    )
    list_filter = (
        "seance__saison",
        "seance__activite",
        "reponse",
        "covoiturage",
        "participe_pique_nique",
    )
    search_fields = (
        "adherent__nom",
        "adherent__prenom",
        "adherent__email",
        "seance__activite__nom",
    )
    autocomplete_fields = ("seance", "adherent")
    readonly_fields = (
        "token",
        "date_creation",
        "date_modification",
        "date_reponse",
    )