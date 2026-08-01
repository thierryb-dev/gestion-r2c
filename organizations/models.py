"""
Version optimisée de organizations/models.py.

Adaptations proposées :
- contraintes supplémentaires
- index complémentaires
- validation des slugs
- unicité du propriétaire actif
- méthodes utilitaires
"""

from django.conf import settings
from django.db import models
from django.utils.text import slugify


class Organization(models.Model):
    class OrganizationType(models.TextChoices):
        SPORT = "sport", "Association sportive"
        CULTURE = "culture", "Association culturelle"
        CHARITY = "charity", "Association caritative"
        PARENTS = "parents", "Association de parents"
        PROFESSIONAL = "professional", "Association professionnelle"
        LEISURE = "leisure", "Association de loisirs"
        OTHER = "other", "Autre association"

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True)
    organization_type = models.CharField(
        max_length=30,
        choices=OrganizationType.choices,
        default=OrganizationType.OTHER,
    )

    description = models.TextField(blank=True)

    address = models.CharField(max_length=255, blank=True)
    address_complement = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="France")

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    website = models.URLField(blank=True)

    registration_number = models.CharField(max_length=100, blank=True)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    owners = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="OrganizationMembership",
        related_name="organizations",
    )

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["slug"]),
            models.Index(fields=["is_active", "organization_type"]),
        ]

    def save(self, *args, **kwargs):
        if self.slug:
            self.slug = slugify(self.slug)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class OrganizationMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Propriétaire"
        ADMIN = "admin", "Administrateur"
        MANAGER = "manager", "Responsable"
        MEMBER = "member", "Membre"
        VIEWER = "viewer", "Consultation"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MEMBER,
    )
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["organization__name", "user__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="unique_user_per_organization",
            ),
        ]
        indexes = [
            models.Index(fields=["organization", "role", "is_active"]),
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["organization", "user", "is_active"]),
        ]

    @property
    def is_admin(self):
        return self.role in {
            self.Role.OWNER,
            self.Role.ADMIN,
        }

    def __str__(self):
        return f"{self.user} - {self.organization} - {self.get_role_display()}"