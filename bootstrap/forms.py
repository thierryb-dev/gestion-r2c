from django import forms

from club.models import Club
from organizations.models import Organization


class OrganizationSetupForm(forms.ModelForm):
    """Formulaire de création de la première organisation SaaS."""

    class Meta:
        model = Organization
        fields = (
            "name",
            "slug",
            "organization_type",
            "description",
            "address",
            "address_complement",
            "postal_code",
            "city",
            "country",
            "email",
            "phone",
            "website",
            "registration_number",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "address": forms.TextInput(
                attrs={"autocomplete": "street-address"}
            ),
            "address_complement": forms.TextInput(
                attrs={"autocomplete": "address-line2"}
            ),
            "postal_code": forms.TextInput(
                attrs={"autocomplete": "postal-code"}
            ),
            "city": forms.TextInput(
                attrs={"autocomplete": "address-level2"}
            ),
            "country": forms.TextInput(
                attrs={"autocomplete": "country-name"}
            ),
            "email": forms.EmailInput(
                attrs={"autocomplete": "email"}
            ),
            "phone": forms.TextInput(
                attrs={"autocomplete": "tel"}
            ),
            "website": forms.URLInput(
                attrs={"placeholder": "https://exemple.fr"}
            ),
        }
        help_texts = {
            "slug": (
                "Identifiant utilisé dans les URL. "
                "Exemple : association-sportive-atlantique."
            ),
            "registration_number": (
                "Numéro RNA, SIREN ou autre identifiant officiel."
            ),
        }

    def clean_name(self):
        return (self.cleaned_data.get("name") or "").strip()

    def clean_slug(self):
        return (self.cleaned_data.get("slug") or "").strip().lower()


class ClubSetupForm(forms.ModelForm):
    """Formulaire de création du premier club lié à l'organisation."""

    class Meta:
        model = Club
        fields = (
            "nom",
            "sigle",
            "description",
            "adresse",
            "complement_adresse",
            "code_postal",
            "ville",
            "pays",
            "email",
            "telephone",
            "site_web",
            "numero_association",
            "assurance",
            "responsable_nom",
            "responsable_prenom",
            "responsable_email",
            "responsable_telephone",
            "seuil_absence_jours",
            "seuil_assiduite_faible",
            "seuil_assiduite_alerte",
            "export_json_active",
            "export_csv_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "adresse": forms.TextInput(
                attrs={"autocomplete": "street-address"}
            ),
            "complement_adresse": forms.TextInput(
                attrs={"autocomplete": "address-line2"}
            ),
            "code_postal": forms.TextInput(
                attrs={"autocomplete": "postal-code"}
            ),
            "ville": forms.TextInput(
                attrs={"autocomplete": "address-level2"}
            ),
            "pays": forms.TextInput(
                attrs={"autocomplete": "country-name"}
            ),
            "email": forms.EmailInput(
                attrs={"autocomplete": "email"}
            ),
            "telephone": forms.TextInput(
                attrs={"autocomplete": "tel"}
            ),
            "site_web": forms.URLInput(
                attrs={"placeholder": "https://exemple.fr"}
            ),
            "responsable_email": forms.EmailInput(
                attrs={"autocomplete": "email"}
            ),
            "responsable_telephone": forms.TextInput(
                attrs={"autocomplete": "tel"}
            ),
        }
        help_texts = {
            "sigle": (
                "Abréviation affichée dans l'interface. "
                "Exemple : ASA."
            ),
            "seuil_absence_jours": (
                "Nombre de jours sans présence avant apparition "
                "dans les relances."
            ),
        }

    def __init__(self, *args, organization=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization

    def clean_nom(self):
        return (self.cleaned_data.get("nom") or "").strip()

    def clean_sigle(self):
        return (self.cleaned_data.get("sigle") or "").strip().upper()

    def save(self, commit=True):
        club = super().save(commit=False)

        if self.organization is not None:
            club.organization = self.organization

        if commit:
            club.save()

        return club