import csv
import io

from django import forms
from django.db import models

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
    normaliser_email,
    normaliser_nom,
    normaliser_prenom,
    normaliser_telephone,
)


MAX_CONTACT_CSV_SIZE = 2 * 1024 * 1024
MAX_CONTACT_CSV_ROWS = 5_000


# =============================================================================
# AIDES FORMULAIRES — TRI ET AFFICHAGE ALPHABÉTIQUE DES ADHÉRENTS
# =============================================================================

def label_adherent_alpha(adherent):
    """Libellé homogène dans les listes déroulantes : NOM Prénom — email."""
    identite = f"{adherent.nom} {adherent.prenom}".strip()
    if adherent.email:
        return f"{identite} — {adherent.email}"
    if adherent.telephone:
        return f"{identite} — {adherent.telephone}"
    return identite


def extraire_club_formulaire(kwargs):
    """Extrait le tenant sans transmettre d'argument inconnu à Django Forms.

    Les vues peuvent appeler un formulaire avec ``club=club`` ou ``request=request``.
    L'absence de club conserve un queryset vide pour les données tenantées sensibles.
    """
    request = kwargs.pop('request', None)
    club = kwargs.pop('club', None)
    if club is not None:
        return club
    organization = getattr(request, 'organization', None) if request is not None else None
    return getattr(organization, 'legacy_club', None) if organization is not None else None


def filtrer_queryset_club(queryset, club, lookup='club'):
    """Applique un cloisonnement SaaS strict à un queryset.

    L'absence de club retourne toujours un queryset vide. Les catalogues
    volontairement globaux doivent être utilisés directement, sans passer par
    cette fonction.
    """
    if club is None:
        return queryset.none()
    return queryset.filter(**{lookup: club})


def queryset_adherents_alpha(statut_actif=True, club=None):
    qs = Adherent.objects.select_related('club')
    qs = filtrer_queryset_club(qs, club)
    if statut_actif:
        qs = qs.filter(statut__in=['actif', 'invite'])
    return qs.order_by('nom', 'prenom', 'email')


def configurer_champ_adherents(field, recherche=None, club=None):
    """Applique le tri, le libellé lisible et un filtrage intelligent à un champ adhérent/coach.

    La recherche accepte plusieurs mots : nom, prénom, email ou téléphone.
    """
    qs = queryset_adherents_alpha(club=club)
    recherche = (recherche or '').strip()
    if recherche:
        for terme in recherche.split():
            qs = qs.filter(
                models.Q(nom__icontains=terme) |
                models.Q(prenom__icontains=terme) |
                models.Q(email__icontains=terme) |
                models.Q(telephone__icontains=terme)
            )
    field.queryset = qs
    field.label_from_instance = label_adherent_alpha
    field.widget.attrs.setdefault('data-placeholder', 'Rechercher par nom, prénom, email ou téléphone')
    return field


def label_lieu_alpha(lieu):
    """Libellé homogène des lieux dans les listes déroulantes."""
    libelle = lieu.nom
    if lieu.commune:
        libelle += f" — {lieu.commune}"
    type_lieu = lieu.get_type_lieu_display() if hasattr(lieu, 'get_type_lieu_display') else ''
    if type_lieu:
        libelle += f" ({type_lieu})"
    return libelle

class BootstrapFormMixin:
    """Applique les classes Bootstrap sans dégrader les cases et boutons radio."""

    def __init__(self, *args, **kwargs):
        # Les formulaires sans logique tenant peuvent aussi recevoir ces arguments.
        kwargs.pop('request', None)
        kwargs.pop('club', None)
        super().__init__(*args, **kwargs)

    @staticmethod
    def _ajouter_classe(widget, classe):
        classes = widget.attrs.get('class', '').split()
        if classe not in classes:
            classes.append(classe)
        widget.attrs['class'] = ' '.join(classes)

    def _style_fields(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                self._ajouter_classe(widget, 'form-check-input')
            elif isinstance(widget, forms.CheckboxSelectMultiple):
                self._ajouter_classe(widget, 'form-check-list')
            else:
                self._ajouter_classe(widget, 'form-control')


class ClubForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Club
        fields = ['nom','sigle','description','adresse','complement_adresse','code_postal','ville','pays','email','telephone','site_web','numero_association','assurance','responsable_nom','responsable_prenom','responsable_email','responsable_telephone','seuil_absence_jours','seuil_assiduite_faible','seuil_assiduite_alerte','export_csv_active','export_json_active','actif']
        widgets = {'description': forms.Textarea(attrs={'rows':3, 'placeholder':'Exemple : Association sportive locale.'})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self._style_fields()


class ActiviteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Activite
        fields = ['nom','description','active']
        widgets = {
            'nom': forms.TextInput(attrs={'placeholder':'Exemple : Course à pied'}),
            'description': forms.Textarea(attrs={'rows':3,'placeholder':'Exemple : Entraînements course à pied du club.'}),
        }
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self._style_fields()


class LieuSeanceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = LieuSeance
        fields = ['nom', 'type_lieu', 'adresse', 'commune', 'precisions', 'actif']
        widgets = {
            'nom': forms.TextInput(attrs={'placeholder': "Exemple : Château d'eau ou Forêt d'Escoublac"}),
            'adresse': forms.TextInput(attrs={'placeholder': 'Adresse, parking, point GPS ou point de repère'}),
            'commune': forms.TextInput(attrs={'placeholder': 'Exemple : Le Croisic ou La Baule'}),
            'precisions': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Stationnement, accès, consignes particulières, zone exacte du spot.'}),
        }
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class SaisonSportiveForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = SaisonSportive
        fields = [
            'nom',
            'date_debut',
            'date_fin',
            'active',
            'cloturee',
        ]
        widgets = {
            'nom': forms.TextInput(
                attrs={'placeholder': 'Exemple : 2026-2027'}
            ),
            'date_debut': forms.DateInput(attrs={'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        self.club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)

        if self.club is None and self.instance.pk:
            self.club = self.instance.club

        self.fields['date_inscription'].input_formats = ['%Y-%m-%d']
        self.fields['date_inscription'].label = 'Date de première adhésion connue'
        self._style_fields()

    def clean(self):
        cleaned_data = super().clean()

        if self.club is None:
            raise forms.ValidationError(
                "Aucune association active n'est disponible."
            )

        return cleaned_data

    def save(self, commit=True):
        saison = super().save(commit=False)
        saison.club = self.club

        if commit:
            saison.save()

        return saison


class AdherentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Adherent
        fields = [
            'prenom',
            'nom',
            'email',
            'telephone',
            'statut',
            'date_inscription',
            'notes',
        ]
        widgets = {
            'prenom': forms.TextInput(attrs={'placeholder': 'Marie'}),
            'nom': forms.TextInput(attrs={'placeholder': 'Durand'}),
            'email': forms.EmailInput(
                attrs={
                    'placeholder': 'prenom.nom@example.fr',
                    'autocomplete': 'email',
                }
            ),
            'telephone': forms.TextInput(
                attrs={
                    'placeholder': '06 12 34 56 78',
                    'inputmode': 'tel',
                    'pattern': '[0-9 +().-]{10,20}',
                    'title': 'Exemple : 06 12 34 56 78',
                }
            ),
            'date_inscription': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        self.club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)

        if self.club is None and self.instance.pk:
            self.club = self.instance.club

        self._style_fields()

    def clean(self):
        cleaned_data = super().clean()

        if self.club is None:
            raise forms.ValidationError(
                "Aucune association active n'est disponible."
            )

        return cleaned_data

    def clean_nom(self):
        return normaliser_nom(self.cleaned_data.get('nom'))

    def clean_prenom(self):
        return normaliser_prenom(self.cleaned_data.get('prenom'))

    def clean_email(self):
        return normaliser_email(self.cleaned_data.get('email'))

    def clean_telephone(self):
        return normaliser_telephone(self.cleaned_data.get('telephone'))

    def save(self, commit=True):
        adherent = super().save(commit=False)
        adherent.club = self.club

        if commit:
            adherent.save()

        return adherent


class InscriptionActiviteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = InscriptionActivite
        fields = ['activite','saison','date_debut','date_fin','active']
        widgets = {'date_debut': forms.DateInput(attrs={'type':'date'}), 'date_fin': forms.DateInput(attrs={'type':'date'})}
    def __init__(self, *args, adherent=None, **kwargs):
        club = extraire_club_formulaire(kwargs)
        self.adherent = adherent
        if club is None and adherent is not None:
            club = adherent.club
        super().__init__(*args, **kwargs)
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.filter(active=True), club).order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).select_related('club').order_by('-date_debut') if club else SaisonSportive.objects.none()
        saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison_active and not self.initial.get('saison') and not self.instance.pk:
            self.initial['saison'] = saison_active
            adherent_initial = self.initial.get('adherent')
            date_adhesion = None
            if adherent_initial:
                adhesion = AdhesionSaison.objects.filter(adherent=adherent_initial, saison=saison_active).first()
                date_adhesion = adhesion.date_adhesion if adhesion else None
            self.initial['date_debut'] = date_adhesion or saison_active.date_debut
        self._style_fields()
    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.adherent:
            obj.adherent = self.adherent
        if commit: obj.save()
        return obj


class SeanceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Seance
        fields = [
            'club','saison','activite','coachs','date','heure_debut','heure_fin',
            'lieu_rendez_vous_obj','lieu_seance_obj','lieu_rendez_vous','lieu_seance','precisions_lieu',
            'pique_nique_possible','precisions_sondage','annulee','motif_annulation','commentaire_annulation'
        ]
        widgets = {
            'date': forms.DateInput(format='%Y-%m-%d', attrs={'type':'date'}),
            'heure_debut': forms.TimeInput(format='%H:%M', attrs={'type':'time'}),
            'heure_fin': forms.TimeInput(format='%H:%M', attrs={'type':'time'}),
            'lieu_rendez_vous': forms.TextInput(attrs={'placeholder':"Exemple : Château d'eau, Le Croisic"}),
            'lieu_seance': forms.TextInput(attrs={'placeholder':"Exemple : Forêt d'Escoublac, La Baule"}),
            'precisions_lieu': forms.Textarea(attrs={'rows':3, 'placeholder':'Exemple : prévoir chaussures adaptées, parcours côtier, stationnement conseillé.'}),
            'precisions_sondage': forms.Textarea(attrs={'rows':3, 'placeholder':'Message libre à ajouter au sondage WhatsApp.'}),
            'commentaire_annulation': forms.Textarea(attrs={'rows':3}),
        }
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        if club is None and self.instance.pk:
            club = self.instance.club
        self.fields['club'].queryset = Club.objects.filter(pk=club.pk) if club else Club.objects.none()
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).select_related('club').order_by('-date_debut') if club else SaisonSportive.objects.none()
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.filter(active=True), club).order_by('nom')
        self.fields['date'].input_formats = ['%Y-%m-%d']
        self.fields['heure_debut'].input_formats = ['%H:%M', '%H:%M:%S']
        self.fields['heure_fin'].input_formats = ['%H:%M', '%H:%M:%S']

        lieux_rdv = filtrer_queryset_club(LieuSeance.objects.filter(actif=True, type_lieu__in=['rendez_vous', 'mixte']), club).order_by('nom', 'commune')
        lieux_spot = filtrer_queryset_club(LieuSeance.objects.filter(actif=True, type_lieu__in=['seance', 'mixte']), club).order_by('nom', 'commune')
        self.fields['lieu_rendez_vous_obj'].queryset = lieux_rdv
        self.fields['lieu_seance_obj'].queryset = lieux_spot
        self.fields['lieu_rendez_vous_obj'].label_from_instance = label_lieu_alpha
        self.fields['lieu_seance_obj'].label_from_instance = label_lieu_alpha

        # Pour déclarer une séance proprement, ces données structurantes sont obligatoires.
        self.fields['club'].required = True
        self.fields['saison'].required = True
        self.fields['activite'].required = True
        self.fields['lieu_rendez_vous_obj'].required = True
        self.fields['lieu_seance_obj'].required = True

        self.fields['club'].empty_label = 'Choisir le club'
        self.fields['saison'].empty_label = 'Choisir la saison sportive'
        self.fields['activite'].empty_label = 'Choisir l’activité'
        self.fields['lieu_rendez_vous_obj'].label = 'Lieu de rendez-vous / point de rassemblement'
        self.fields['lieu_seance_obj'].label = 'Lieu réel de séance / spot'
        self.fields['lieu_rendez_vous_obj'].empty_label = 'Choisir le lieu de rendez-vous'
        self.fields['lieu_seance_obj'].empty_label = 'Choisir le lieu réel de séance / spot'

        # Listes déroulantes filtrables côté interface.
        for name in ['club', 'saison', 'activite', 'lieu_rendez_vous_obj', 'lieu_seance_obj', 'coachs']:
            if name in self.fields:
                self.fields[name].widget.attrs['data-smart-select'] = '1'
                self.fields[name].widget.attrs['smart_select'] = '1'

        # Initialisation intelligente pour accélérer le parcours.
        if not self.instance.pk:
            if self.fields['club'].queryset.count() == 1:
                self.initial.setdefault('club', self.fields['club'].queryset.first())
            saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
            if saison_active:
                self.initial.setdefault('saison', saison_active)
            if lieux_rdv.count() == 1:
                self.initial.setdefault('lieu_rendez_vous_obj', lieux_rdv.first())
            if lieux_spot.count() == 1:
                self.initial.setdefault('lieu_seance_obj', lieux_spot.first())

        configurer_champ_adherents(self.fields['coachs'], club=club)
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        club = cleaned.get('club')
        saison = cleaned.get('saison')
        rdv_obj = cleaned.get('lieu_rendez_vous_obj')
        spot_obj = cleaned.get('lieu_seance_obj')

        if club and saison and saison.club_id != club.id:
            self.add_error('saison', 'La saison sportive sélectionnée ne correspond pas au club choisi.')

        if rdv_obj:
            cleaned['lieu_rendez_vous'] = rdv_obj.libelle_court
        else:
            self.add_error('lieu_rendez_vous_obj', 'Choisissez un lieu de rendez-vous dans la liste.')

        if spot_obj:
            cleaned['lieu_seance'] = spot_obj.libelle_court
        else:
            self.add_error('lieu_seance_obj', 'Choisissez le lieu réel de séance / spot dans la liste.')

        return cleaned


class SondageSeanceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Seance
        fields = ['lieu_rendez_vous_obj','lieu_seance_obj','lieu_rendez_vous','lieu_seance','precisions_lieu','pique_nique_possible','precisions_sondage']
        widgets = {
            'lieu_rendez_vous': forms.TextInput(attrs={'placeholder':"Exemple : Château d'eau, Le Croisic"}),
            'lieu_seance': forms.TextInput(attrs={'placeholder':"Exemple : Forêt d'Escoublac, La Baule"}),
            'precisions_lieu': forms.Textarea(attrs={'rows':4, 'placeholder':'Précisions sur le lieu, le parcours, le stationnement, la météo, le matériel.'}),
            'precisions_sondage': forms.Textarea(attrs={'rows':4, 'placeholder':'Informations complémentaires à copier dans le message WhatsApp.'}),
        }
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        if club is None and self.instance.pk:
            club = self.instance.club
        self.fields['lieu_rendez_vous_obj'].queryset = filtrer_queryset_club(LieuSeance.objects.filter(
            actif=True, type_lieu__in=['rendez_vous', 'mixte']
        ), club).order_by('nom', 'commune')
        self.fields['lieu_seance_obj'].queryset = filtrer_queryset_club(LieuSeance.objects.filter(
            actif=True, type_lieu__in=['seance', 'mixte']
        ), club).order_by('nom', 'commune')
        self.fields['lieu_rendez_vous_obj'].label = 'Lieu de rendez-vous / point de rassemblement'
        self.fields['lieu_seance_obj'].label = 'Lieu réel de séance / spot'
        self.fields['lieu_rendez_vous_obj'].empty_label = 'Choisir le lieu de rendez-vous ou conserver le texte libre'
        self.fields['lieu_seance_obj'].empty_label = 'Choisir le lieu réel de séance / spot ou conserver le texte libre'
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        rdv_obj = cleaned.get('lieu_rendez_vous_obj')
        spot_obj = cleaned.get('lieu_seance_obj')
        if rdv_obj and not cleaned.get('lieu_rendez_vous'):
            cleaned['lieu_rendez_vous'] = rdv_obj.libelle_court
        if spot_obj and not cleaned.get('lieu_seance'):
            cleaned['lieu_seance'] = spot_obj.libelle_court
        return cleaned


class AnnulationSeanceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Seance
        fields = ['motif_annulation','commentaire_annulation']
        widgets = {'commentaire_annulation': forms.Textarea(attrs={'rows':3, 'placeholder':'Précisions utiles.'})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.fields['motif_annulation'].required = True; self._style_fields()


class PresenceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Presence
        fields = ['statut','commentaire']
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self._style_fields()


class StatistiquesFilterForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), required=False)
    activite = forms.ModelChoiceField(queryset=Activite.objects.none(), required=False)
    coach = forms.ModelChoiceField(queryset=Adherent.objects.none(), required=False)
    date_debut = forms.DateField(required=False, widget=forms.DateInput(attrs={'type':'date'}))
    date_fin = forms.DateField(required=False, widget=forms.DateInput(attrs={'type':'date'}))
    niveau = forms.ChoiceField(required=False, choices=[('', 'Tous'), ('faible','Assiduité faible'), ('alerte','Assiduité critique')])
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).order_by('-date_debut') if club else SaisonSportive.objects.none()
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.all(), club).order_by('nom')
        configurer_champ_adherents(self.fields['coach'], club=club)
        self._style_fields()


class ImportGoogleContactsUploadForm(BootstrapFormMixin, forms.Form):
    club = forms.ModelChoiceField(queryset=Club.objects.none(), label='Association')
    fichier = forms.FileField(label='Fichier CSV Google Contacts')
    statut = forms.ChoiceField(label='Statut par défaut', choices=Adherent.STATUT_CHOICES, initial='actif')
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['club'].queryset = Club.objects.filter(pk=club.pk) if club else Club.objects.none()
        if club:
            self.initial.setdefault('club', club)
        self._style_fields()
    def clean_fichier(self):
        fichier = self.cleaned_data['fichier']
        if not fichier.name.lower().endswith('.csv'):
            raise forms.ValidationError('Veuillez importer un fichier CSV.')
        if fichier.size > MAX_CONTACT_CSV_SIZE:
            raise forms.ValidationError(
                'Le fichier CSV dépasse la taille maximale autorisée de 2 Mo.'
            )
        return fichier


def extraire_contacts_google_csv(uploaded_file, club):
    """Extrait au plus 5 000 contacts et normalise les données importées."""
    if club is None:
        raise forms.ValidationError("Aucune association n'est disponible pour l'import.")

    uploaded_file.seek(0)
    raw = uploaded_file.read(MAX_CONTACT_CSV_SIZE + 1)
    if len(raw) > MAX_CONTACT_CSV_SIZE:
        raise forms.ValidationError(
            'Le fichier CSV dépasse la taille maximale autorisée de 2 Mo.'
        )

    texte = raw.decode('utf-8-sig', errors='replace')
    reader = csv.DictReader(io.StringIO(texte))
    if not reader.fieldnames:
        raise forms.ValidationError('Le fichier CSV ne contient aucun en-tête exploitable.')

    rows = []
    emails_existants = {
        email.lower()
        for email in Adherent.objects.filter(club=club)
        .exclude(email='')
        .values_list('email', flat=True)
    }

    for idx, row in enumerate(reader, start=1):
        if idx > MAX_CONTACT_CSV_ROWS:
            raise forms.ValidationError(
                'Le fichier CSV dépasse la limite de 5 000 contacts.'
            )
        prenom = (row.get('Given Name') or row.get('Prénom') or row.get('First Name') or '').strip()
        nom = (row.get('Family Name') or row.get('Nom') or row.get('Last Name') or '').strip()
        display = (row.get('Name') or row.get('Nom complet') or '').strip()
        if not prenom and not nom and display:
            parts = display.split()
            prenom = parts[0] if parts else ''
            nom = ' '.join(parts[1:]) if len(parts) > 1 else ''
        email = normaliser_email(
            row.get('E-mail 1 - Value')
            or row.get('Email 1 - Value')
            or row.get('E-mail Address')
            or row.get('Email')
            or ''
        )
        telephone = normaliser_telephone(
            row.get('Phone 1 - Value')
            or row.get('Téléphone 1 - Value')
            or row.get('Phone')
            or row.get('Téléphone')
            or ''
        )
        prenom = normaliser_prenom(prenom)
        nom = normaliser_nom(nom)
        valide = bool(prenom or nom or email)
        doublon = bool(email and email.lower() in emails_existants)
        rows.append({
            'index': idx,
            'prenom': prenom,
            'nom': nom,
            'email': email,
            'telephone': telephone,
            'valide': valide,
            'doublon': doublon,
        })
    return rows

# =============================================================================
# V7 - Inscriptions, conseil d'administration et manifestations
# =============================================================================



class AdhesionSaisonForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = AdhesionSaison
        fields = [
            'adherent', 'saison', 'date_adhesion', 'date_fin',
            'statut', 'profil', 'inclure_statistiques', 'commentaire',
        ]
        widgets = {
            'date_adhesion': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'date_fin': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'commentaire': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Précisions administratives, retour après interruption, participation ponctuelle…',
            }),
        }

    def __init__(self, *args, recherche_adherent=None, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        configurer_champ_adherents(
            self.fields['adherent'], recherche=recherche_adherent, club=club
        )
        self.fields['saison'].queryset = (
            SaisonSportive.objects.filter(club=club)
            .select_related('club').order_by('-date_debut')
            if club else SaisonSportive.objects.none()
        )
        self.fields['date_adhesion'].input_formats = ['%Y-%m-%d']
        self.fields['date_fin'].input_formats = ['%Y-%m-%d']
        self.fields['date_adhesion'].label = (
            "Date de l’adhésion, du renouvellement ou de la réadhésion"
        )
        saison_id = self.data.get('saison') or getattr(
            self.initial.get('saison'), 'pk', self.initial.get('saison')
        )
        saison = self.fields['saison'].queryset.filter(pk=saison_id).first() if saison_id else None
        if saison is None and not self.instance.pk:
            saison = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison and not self.data.get('date_adhesion') and not self.instance.pk:
            self.initial.setdefault('saison', saison)
            self.initial.setdefault('date_adhesion', saison.date_debut)
        if saison:
            self.fields['date_adhesion'].widget.attrs.update({
                'min': saison.date_debut.isoformat(),
                'max': saison.date_fin.isoformat(),
            })
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        profil = cleaned.get('profil')
        if profil in AdhesionSaison.PROFILS_HORS_STATISTIQUES_PAR_DEFAUT and 'inclure_statistiques' not in self.changed_data:
            cleaned['inclure_statistiques'] = False
        return cleaned


class AdhesionSaisonFilterForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), required=False, label='Saison')
    statut = forms.ChoiceField(required=False, choices=[('', 'Tous')] + AdhesionSaison.STATUT_CHOICES, label='Statut')
    q = forms.CharField(required=False, label='Recherche', widget=forms.TextInput(attrs={'placeholder': 'Nom, prénom, email ou téléphone'}))

    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).select_related('club').order_by('-date_debut', 'club__nom') if club else SaisonSportive.objects.none()
        self._style_fields()



class AdhesionGroupeSaisonChoixForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), label='Saison / exercice')
    date_adhesion_defaut = forms.DateField(
        label="Date proposée (début de saison par défaut)",
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
    )
    statut = forms.ChoiceField(
        label='Statut administratif à appliquer',
        choices=AdhesionSaison.STATUT_CHOICES,
        initial='actif',
    )
    profil = forms.ChoiceField(
        label='Profil à appliquer',
        choices=AdhesionSaison.PROFIL_CHOICES,
        initial='membre',
    )
    inclure_statistiques = forms.BooleanField(
        label='Inclure dans les statistiques régulières',
        required=False,
        initial=True,
    )

    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = (
            SaisonSportive.objects.filter(club=club)
            .select_related('club').order_by('-date_debut')
            if club else SaisonSportive.objects.none()
        )
        self.fields['date_adhesion_defaut'].input_formats = ['%Y-%m-%d']
        saison_id = self.data.get('saison') or getattr(
            self.initial.get('saison'), 'pk', self.initial.get('saison')
        )
        saison = self.fields['saison'].queryset.filter(pk=saison_id).first() if saison_id else None
        if saison is None:
            saison = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison and not self.data.get('date_adhesion_defaut'):
            self.initial.setdefault('saison', saison)
            self.initial.setdefault('date_adhesion_defaut', saison.date_debut)
        if saison:
            self.fields['date_adhesion_defaut'].widget.attrs.update({
                'min': saison.date_debut.isoformat(),
                'max': saison.date_fin.isoformat(),
            })
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        saison = cleaned.get('saison')
        date_adhesion = cleaned.get('date_adhesion_defaut')
        profil = cleaned.get('profil')
        if saison and date_adhesion and not (saison.date_debut <= date_adhesion <= saison.date_fin):
            raise forms.ValidationError('La date doit être comprise dans la saison / l’exercice.')
        if profil in AdhesionSaison.PROFILS_HORS_STATISTIQUES_PAR_DEFAUT and 'inclure_statistiques' not in self.changed_data:
            cleaned['inclure_statistiques'] = False
        return cleaned



class InscriptionActiviteGlobalForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = InscriptionActivite
        fields = ['adherent', 'activite', 'saison', 'date_debut', 'date_fin', 'active']
        widgets = {'date_debut': forms.DateInput(attrs={'type': 'date'}), 'date_fin': forms.DateInput(attrs={'type': 'date'})}
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        configurer_champ_adherents(self.fields['adherent'], club=club)
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.all(), club).order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).select_related('club').order_by('-date_debut') if club else SaisonSportive.objects.none()
        saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison_active and not self.initial.get('saison') and not self.instance.pk:
            self.initial['saison'] = saison_active
            adherent_initial = self.initial.get('adherent')
            date_adhesion = None
            if adherent_initial:
                adhesion = AdhesionSaison.objects.filter(adherent=adherent_initial, saison=saison_active).first()
                date_adhesion = adhesion.date_adhesion if adhesion else None
            self.initial['date_debut'] = date_adhesion or saison_active.date_debut
        self._style_fields()


class InscriptionActiviteFilterForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), required=False, label='Saison')
    activite = forms.ModelChoiceField(queryset=Activite.objects.none(), required=False, label='Activité')
    adherent = forms.ModelChoiceField(queryset=Adherent.objects.none(), required=False, label='Adhérent')
    active = forms.ChoiceField(required=False, choices=[('', 'Toutes'), ('1', 'Actives'), ('0', 'Inactives')], label='Statut')
    q = forms.CharField(required=False, label='Recherche', widget=forms.TextInput(attrs={'placeholder': 'Nom, prénom, email'}))
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).order_by('-date_debut') if club else SaisonSportive.objects.none()
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.all(), club).order_by('nom')
        configurer_champ_adherents(self.fields['adherent'], club=club)
        self._style_fields()


class InscriptionGroupeActiviteChoixForm(BootstrapFormMixin, forms.Form):
    """
    Formulaire de préparation de l'inscription groupée à une activité.

    Il permet de choisir la saison, l'activité et la date de début proposée
    par défaut à tous les adhérents affichés dans la liste.
    """
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), label='Saison sportive')
    activite = forms.ModelChoiceField(queryset=Activite.objects.none(), label='Activité')
    date_debut_defaut = forms.DateField(
        label="Date d'adhésion proposée",
        required=True,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).select_related('club').order_by('-date_debut') if club else SaisonSportive.objects.none()
        self.fields['activite'].queryset = filtrer_queryset_club(Activite.objects.filter(active=True), club).order_by('nom')

        saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        saison_pour_bornes = None
        saison_id = None
        if self.data.get('saison'):
            saison_id = self.data.get('saison')
        elif self.initial.get('saison'):
            saison_id = getattr(self.initial.get('saison'), 'pk', self.initial.get('saison'))

        if saison_id:
            saison_pour_bornes = self.fields['saison'].queryset.filter(pk=saison_id).first()

        if saison_active and not self.initial.get('saison') and not self.data.get('saison'):
            self.initial['saison'] = saison_active
            self.initial['date_debut_defaut'] = saison_active.date_debut
            saison_pour_bornes = saison_active

        if saison_pour_bornes:
            self.fields['date_debut_defaut'].widget.attrs.update({
                'min': saison_pour_bornes.date_debut.isoformat(),
                'max': saison_pour_bornes.date_fin.isoformat(),
                'title': 'La date doit être comprise dans la saison sportive.',
            })

        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        saison = cleaned.get('saison')
        date_debut = cleaned.get('date_debut_defaut')
        if saison and date_debut:
            if date_debut < saison.date_debut or date_debut > saison.date_fin:
                raise forms.ValidationError("La date proposée doit être comprise dans la saison sportive.")
        return cleaned


class ConfigurationGouvernanceForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ConfigurationGouvernance
        fields = [
            'libelle_instance', 'mode_renouvellement', 'duree_mandat_annees',
            'gestion_sieges', 'cooptation_autorisee',
            'ratification_cooptation_obligatoire', 'regle_personnalisee', 'actif',
        ]
        widgets = {'regle_personnalisee': forms.Textarea(attrs={'rows': 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class FonctionConseilAdministrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = FonctionConseilAdministration
        fields = ['nom', 'description', 'ordre_affichage', 'active']
        widgets = {
            'nom': forms.TextInput(attrs={'placeholder': 'Exemple : Président, Trésorier, Responsable communication'}),
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        self.club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        if self.club is None and self.instance.pk:
            self.club = self.instance.club
        self._style_fields()

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.club = self.club
        if commit:
            obj.save()
        return obj


class SiegeConseilAdministrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = SiegeConseilAdministration
        fields = ['reference', 'libelle', 'groupe_renouvellement', 'date_debut_mandat', 'date_fin_mandat', 'actif', 'notes']
        widgets = {
            'date_debut_mandat': forms.DateInput(attrs={'type': 'date'}),
            'date_fin_mandat': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        self.club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        self._style_fields()

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.club = self.club
        if commit:
            obj.save()
        return obj


class MembreConseilAdministrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MembreConseilAdministration
        fields = [
            'adherent', 'saison', 'siege', 'remplace_mandat', 'fonctions',
            'date_debut', 'date_fin', 'date_fin_reelle', 'mode_entree',
            'mode_sortie', 'motif_sortie', 'statut_mandat', 'tiers_sortant',
            'date_cooptation', 'statut_ratification', 'date_validation_ag',
            'decision_ag', 'actif', 'ordre_affichage', 'notes',
        ]
        widgets = {
            'fonctions': forms.CheckboxSelectMultiple(),
            'date_debut': forms.DateInput(attrs={'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'type': 'date'}),
            'date_fin_reelle': forms.DateInput(attrs={'type': 'date'}),
            'date_cooptation': forms.DateInput(attrs={'type': 'date'}),
            'date_validation_ag': forms.DateInput(attrs={'type': 'date'}),
            'motif_sortie': forms.Textarea(attrs={'rows': 2}),
            'decision_ag': forms.Textarea(attrs={'rows': 2}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, recherche_adherent=None, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        if club is None and self.instance.pk:
            club = self.instance.saison.club
        configurer_champ_adherents(self.fields['adherent'], recherche=recherche_adherent, club=club)
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).order_by('-date_debut') if club else SaisonSportive.objects.none()
        self.fields['fonctions'].queryset = FonctionConseilAdministration.objects.filter(club=club, active=True).order_by('ordre_affichage', 'nom') if club else FonctionConseilAdministration.objects.none()
        self.fields['siege'].queryset = SiegeConseilAdministration.objects.filter(club=club, actif=True).order_by('reference') if club else SiegeConseilAdministration.objects.none()
        self.fields['remplace_mandat'].queryset = MembreConseilAdministration.objects.filter(saison__club=club, actif=False).select_related('adherent', 'saison', 'siege').order_by('-date_fin_reelle') if club else MembreConseilAdministration.objects.none()
        config = ConfigurationGouvernance.objects.filter(club=club).first() if club else None
        if not config or config.mode_renouvellement != 'tiers':
            self.fields.pop('tiers_sortant', None)
        if not config or not config.gestion_sieges:
            self.fields.pop('siege', None)
            self.fields.pop('remplace_mandat', None)
        saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison_active and not self.instance.pk and not self.data.get('saison'):
            self.initial.setdefault('saison', saison_active)
            self.initial.setdefault('date_debut', saison_active.date_debut)
            self.initial.setdefault('date_fin', saison_active.date_fin)
        self._style_fields()


class SortieMembreConseilForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MembreConseilAdministration
        fields = ['date_fin_reelle', 'mode_sortie', 'motif_sortie']
        widgets = {
            'date_fin_reelle': forms.DateInput(attrs={'type': 'date'}),
            'motif_sortie': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class DecisionCooptationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MembreConseilAdministration
        fields = ['statut_ratification', 'date_validation_ag', 'decision_ag']
        widgets = {
            'date_validation_ag': forms.DateInput(attrs={'type': 'date'}),
            'decision_ag': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['statut_ratification'].choices = [
            ('ratifiee', 'Ratifiée par l’AG'),
            ('refusee', 'Non ratifiée par l’AG'),
        ]
        self._style_fields()


class EvenementClubForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = EvenementClub
        fields = ['club', 'saison', 'titre', 'type_evenement', 'description', 'date_debut', 'date_fin', 'lieu', 'date_limite_reponse', 'accepte_accompagnants', 'demande_taille_tshirt', 'actif']
        widgets = {
            'titre': forms.TextInput(attrs={'placeholder': 'Exemple : Sortie club à Guérande'}),
            'description': forms.Textarea(attrs={'rows': 4}),
            'date_debut': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'date_fin': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'date_limite_reponse': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'lieu': forms.TextInput(attrs={'placeholder': 'Exemple : Salle des fêtes, Le Croisic'}),
        }
    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)
        if club is None and self.instance.pk:
            club = self.instance.club
        self.fields['club'].queryset = Club.objects.filter(pk=club.pk) if club else Club.objects.none()
        self.fields['saison'].queryset = SaisonSportive.objects.filter(club=club).order_by('-date_debut') if club else SaisonSportive.objects.none()
        for nom_champ in ('date_debut', 'date_fin', 'date_limite_reponse'):
            self.fields[nom_champ].input_formats = ['%Y-%m-%dT%H:%M']
        saison_active = self.fields['saison'].queryset.filter(active=True, cloturee=False).first()
        if saison_active and not self.initial.get('saison'):
            self.initial['club'] = saison_active.club
            self.initial['saison'] = saison_active
        self._style_fields()


class ReponseEvenementAdminForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ReponseEvenement
        fields = ['evenement', 'adherent', 'prenom_externe', 'nom_externe', 'email', 'telephone', 'reponse', 'taille_tshirt', 'commentaire']
        widgets = {'commentaire': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, **kwargs):
        evenement = kwargs.pop('evenement', None)
        club = extraire_club_formulaire(kwargs)
        if club is None and evenement is not None:
            club = evenement.club
        super().__init__(*args, **kwargs)
        self.fields['evenement'].queryset = EvenementClub.objects.filter(club=club).order_by('-date_debut') if club else EvenementClub.objects.none()
        configurer_champ_adherents(self.fields['adherent'], club=club)
        if evenement:
            self.initial['evenement'] = evenement
        self._style_fields()


class ReponseEvenementPublicForm(BootstrapFormMixin, forms.ModelForm):
    nb_accompagnants = forms.IntegerField(label="Nombre d'accompagnants", min_value=0, max_value=10, required=False, initial=0)
    class Meta:
        model = ReponseEvenement
        fields = ['reponse', 'taille_tshirt', 'commentaire']
        widgets = {'commentaire': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Commentaire éventuel.'})}
    def __init__(self, *args, evenement=None, **kwargs):
        super().__init__(*args, **kwargs)
        if evenement and not evenement.demande_taille_tshirt:
            self.fields.pop('taille_tshirt', None)
        if evenement and not evenement.accepte_accompagnants:
            self.fields.pop('nb_accompagnants', None)
        self._style_fields()


class ManifestationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Manifestation
        fields = [
            "club",
            "saison",
            "type_manifestation",
            "nom",
            "date",
            "lieu",
            "description",
            "repas_benevoles_prevu",
            "demande_taille_tshirt",
            "active",
        ]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 4}),
            "nom": forms.TextInput(
                attrs={
                    "placeholder": (
                        "Exemple : Forum des associations, Trail, "
                        "Kermesse ou Collecte"
                    )
                }
            ),
            "lieu": forms.TextInput(
                attrs={
                    "placeholder": "Lieu, adresse ou point de rendez-vous"
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        club = extraire_club_formulaire(kwargs)
        super().__init__(*args, **kwargs)

        if club is None and self.instance.pk:
            club = self.instance.club

        self.fields["club"].queryset = (
            Club.objects.filter(pk=club.pk)
            if club
            else Club.objects.none()
        )
        self.fields["saison"].queryset = (
            SaisonSportive.objects.filter(club=club)
            .order_by("-date_debut")
            if club
            else SaisonSportive.objects.none()
        )

        saison_active = self.fields["saison"].queryset.filter(
            active=True,
            cloturee=False,
        ).first()

        if saison_active and not self.initial.get("saison"):
            self.initial["club"] = saison_active.club
            self.initial["saison"] = saison_active

        self._style_fields()


class ServiceManifestationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ServiceManifestation
        fields = [
            "manifestation",
            "type_service",
            "nom",
            "description",
            "capacite_souhaitee",
            "ordre_affichage",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(
        self,
        *args,
        manifestation=None,
        course=None,
        **kwargs,
    ):
        # Compatibilité transitoire avec les anciens appels course=...
        if manifestation is None:
            manifestation = course

        club = extraire_club_formulaire(kwargs)

        if club is None and manifestation is not None:
            club = manifestation.club

        super().__init__(*args, **kwargs)

        self.fields["manifestation"].queryset = (
            Manifestation.objects.filter(club=club)
            .order_by("-date", "nom")
            if club
            else Manifestation.objects.none()
        )

        if manifestation:
            self.initial["manifestation"] = manifestation

        self._style_fields()


class BenevoleManifestationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BenevoleManifestation
        fields = [
            "manifestation",
            "service",
            "adherent",
            "prenom",
            "nom",
            "email",
            "telephone",
            "disponibilite",
            "participe_repas",
            "taille_tshirt",
            "commentaire",
        ]
        widgets = {
            "commentaire": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(
        self,
        *args,
        manifestation=None,
        course=None,
        **kwargs,
    ):
        # Compatibilité transitoire avec les anciens appels course=...
        if manifestation is None:
            manifestation = course

        club = extraire_club_formulaire(kwargs)

        if club is None and manifestation is not None:
            club = manifestation.club

        super().__init__(*args, **kwargs)

        self.fields["manifestation"].queryset = (
            Manifestation.objects.filter(club=club)
            .order_by("-date", "nom")
            if club
            else Manifestation.objects.none()
        )

        self.fields["service"].queryset = (
            ServiceManifestation.objects.filter(
                manifestation__club=club
            )
            .select_related("manifestation")
            .order_by(
                "manifestation__date",
                "ordre_affichage",
                "type_service",
            )
            if club
            else ServiceManifestation.objects.none()
        )

        configurer_champ_adherents(
            self.fields["adherent"],
            club=club,
        )

        if manifestation:
            self.initial["manifestation"] = manifestation
            self.fields["service"].queryset = (
                manifestation.services.order_by(
                    "ordre_affichage",
                    "type_service",
                )
            )

        self._style_fields()


class BenevoleManifestationPublicForm(
    BootstrapFormMixin,
    forms.ModelForm,
):
    class Meta:
        model = BenevoleManifestation
        fields = [
            "service",
            "disponibilite",
            "participe_repas",
            "taille_tshirt",
            "commentaire",
        ]
        widgets = {
            "commentaire": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(
        self,
        *args,
        manifestation=None,
        course=None,
        **kwargs,
    ):
        # Compatibilité transitoire avec les anciens appels course=...
        if manifestation is None:
            manifestation = course

        super().__init__(*args, **kwargs)

        if manifestation:
            self.fields["service"].queryset = (
                manifestation.services.order_by(
                    "ordre_affichage",
                    "type_service",
                )
            )

            if not manifestation.repas_benevoles_prevu:
                self.fields.pop("participe_repas", None)

            if not manifestation.demande_taille_tshirt:
                self.fields.pop("taille_tshirt", None)

        self._style_fields()


# Alias temporaires pour éviter de casser les imports existants pendant la
# migration progressive des vues et des URLs.
CourseNatureForm = ManifestationForm
ServiceCourseNatureForm = ServiceManifestationForm
BenevoleCourseNatureForm = BenevoleManifestationForm
BenevoleCourseNaturePublicForm = BenevoleManifestationPublicForm


# =============================================================================
# V7.2 - Réponse adhérent aux sondages de séance
# =============================================================================


class ReponseSondageSeancePublicForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ReponseSondageSeance
        fields = [
            'reponse',
            'covoiturage',
            'places_covoiturage',
            'lieu_depart_covoiturage',
            'participe_pique_nique',
            'commentaire',
        ]
        widgets = {
            'reponse': forms.RadioSelect,
            'covoiturage': forms.RadioSelect,
            'commentaire': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Précision facultative : retard, lieu de départ, contrainte particulière...',
            }),
            'lieu_depart_covoiturage': forms.TextInput(attrs={
                'placeholder': 'Exemple : Le Croisic, Batz-sur-Mer, Guérande...',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['reponse'].choices = [
            ('oui', 'Oui, je participe'),
            ('non', 'Non, pas cette fois'),
        ]
        self.fields['reponse'].initial = self.instance.reponse if self.instance and self.instance.reponse != 'en_attente' else 'oui'
        self.fields['places_covoiturage'].required = False
        self.fields['lieu_depart_covoiturage'].required = False
        self.fields['commentaire'].required = False
        if self.instance and self.instance.seance_id and not self.instance.seance.pique_nique_possible:
            self.fields.pop('participe_pique_nique', None)
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        covoiturage = cleaned.get('covoiturage')
        places = cleaned.get('places_covoiturage')
        if covoiturage == 'propose' and not places:
            cleaned['places_covoiturage'] = 1
        if covoiturage != 'propose':
            cleaned['places_covoiturage'] = None
        return cleaned