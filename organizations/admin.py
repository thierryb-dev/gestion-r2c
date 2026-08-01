"""
Administration Django de l'application organizations.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest

from .models import Organization, OrganizationMembership


class OrganizationMembershipInline(admin.TabularInline):
    model = OrganizationMembership
    extra = 0
    autocomplete_fields = ("user",)
    fields = (
        "user",
        "role",
        "is_active",
        "joined_at",
    )
    readonly_fields = ("joined_at",)
    show_change_link = True

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return (
            super()
            .get_queryset(request)
            .select_related("user", "organization")
        )


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "slug",
        "organization_type",
        "is_active",
        "member_count",
        "created_at",
    )
    list_filter = (
        "organization_type",
        "is_active",
        "country",
    )
    search_fields = (
        "name",
        "slug",
        "email",
        "city",
        "registration_number",
    )
    prepopulated_fields = {
        "slug": ("name",),
    }
    readonly_fields = (
        "created_at",
        "updated_at",
    )
    inlines = [OrganizationMembershipInline]
    date_hierarchy = "created_at"
    ordering = ("name",)
    actions = (
        "activate_organizations",
        "deactivate_organizations",
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return (
            super()
            .get_queryset(request)
            .prefetch_related("memberships")
        )

    @admin.display(description="Membres")
    def member_count(self, obj: Organization) -> int:
        return obj.memberships.count()

    @admin.action(description="Activer les associations sélectionnées")
    def activate_organizations(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        updated = queryset.update(is_active=True)
        self.message_user(
            request,
            f"{updated} association(s) activée(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Désactiver les associations sélectionnées")
    def deactivate_organizations(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        updated = queryset.update(is_active=False)
        self.message_user(
            request,
            f"{updated} association(s) désactivée(s).",
            level=messages.SUCCESS,
        )


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "user",
        "role",
        "is_active",
        "joined_at",
    )
    list_filter = (
        "role",
        "is_active",
        "organization",
    )
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__email",
        "organization__name",
        "organization__slug",
    )
    autocomplete_fields = (
        "organization",
        "user",
    )
    readonly_fields = ("joined_at",)
    list_select_related = (
        "organization",
        "user",
    )
    date_hierarchy = "joined_at"
    ordering = (
        "organization__name",
        "user__username",
    )
    actions = (
        "activate_memberships",
        "deactivate_memberships",
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return (
            super()
            .get_queryset(request)
            .select_related("organization", "user")
        )

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: OrganizationMembership | None = None,
    ):
        readonly = list(super().get_readonly_fields(request, obj))

        if obj is not None:
            readonly.extend(("organization", "user"))

        return tuple(dict.fromkeys(readonly))

    def formfield_for_choice_field(
        self,
        db_field,
        request: HttpRequest,
        **kwargs,
    ):
        if (
            db_field.name == "role"
            and not request.user.is_superuser
        ):
            kwargs["choices"] = [
                choice
                for choice in OrganizationMembership.Role.choices
                if choice[0] != OrganizationMembership.Role.OWNER
            ]

        return super().formfield_for_choice_field(
            db_field,
            request,
            **kwargs,
        )

    def save_model(
        self,
        request: HttpRequest,
        obj: OrganizationMembership,
        form,
        change: bool,
    ) -> None:
        if (
            obj.role == OrganizationMembership.Role.OWNER
            and not request.user.is_superuser
        ):
            raise PermissionDenied(
                "Seul un superutilisateur peut attribuer "
                "le rôle de propriétaire."
            )

        super().save_model(request, obj, form, change)

    def delete_model(
        self,
        request: HttpRequest,
        obj: OrganizationMembership,
    ) -> None:
        self._ensure_not_last_active_owner(obj)
        super().delete_model(request, obj)

    def delete_queryset(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        for membership in queryset.select_related("organization"):
            self._ensure_not_last_active_owner(membership)

        super().delete_queryset(request, queryset)

    @staticmethod
    def _ensure_not_last_active_owner(
        membership: OrganizationMembership,
    ) -> None:
        if (
            membership.role != OrganizationMembership.Role.OWNER
            or not membership.is_active
        ):
            return

        active_owner_count = (
            OrganizationMembership.objects
            .filter(
                organization=membership.organization,
                role=OrganizationMembership.Role.OWNER,
                is_active=True,
            )
            .exclude(pk=membership.pk)
            .count()
        )

        if active_owner_count == 0:
            raise PermissionDenied(
                "Impossible de supprimer le dernier propriétaire actif "
                "de cette association."
            )

    @admin.action(description="Activer les accès sélectionnés")
    def activate_memberships(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        updated = queryset.update(is_active=True)
        self.message_user(
            request,
            f"{updated} accès activé(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Désactiver les accès sélectionnés")
    @transaction.atomic
    def deactivate_memberships(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        memberships = list(
            queryset.select_related("organization")
        )

        for membership in memberships:
            self._ensure_not_last_active_owner(membership)

        updated = queryset.update(is_active=False)
        self.message_user(
            request,
            f"{updated} accès désactivé(s).",
            level=messages.SUCCESS,
        )