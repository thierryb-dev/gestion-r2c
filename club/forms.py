import csv
import io
from django import forms
from django.db import models
from .models import Activite, Adherent, Club, AdhesionSaison, InscriptionActivite, SaisonSportive, Seance, Presence, LieuSeance, normaliser_nom, normaliser_prenom, normaliser_email, normaliser_telephone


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


def queryset_adherents_alpha(statut_actif=True):
    qs = Adherent.objects.select_related('club')
    if statut_actif:
        qs = qs.filter(statut__in=['actif', 'invite'])
    return qs.order_by('nom', 'prenom', 'email')


def configurer_champ_adherents(field, recherche=None):
    """Applique le tri, le libellé lisible et un filtrage intelligent à un champ adhérent/coach.

    La recherche accepte plusieurs mots : nom, prénom, email ou téléphone.
    """
    qs = queryset_adherents_alpha()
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
    def _style_fields(self):
        for field in self.fields.values():
            css = field.widget.attrs.get('class', '')
            field.widget.attrs['class'] = (css + ' form-control').strip()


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
        fields = ['club','nom','date_debut','date_fin','active','cloturee']
        widgets = {'nom': forms.TextInput(attrs={'placeholder':'Exemple : 2025-2026'}), 'date_debut': forms.DateInput(attrs={'type':'date'}), 'date_fin': forms.DateInput(attrs={'type':'date'})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.fields['club'].queryset = Club.objects.order_by('nom'); self.fields['club'].empty_label = 'Sélectionner une association'; self._style_fields()


class AdherentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Adherent
        fields = ['club','prenom','nom','email','telephone','statut','date_inscription','notes']
        widgets = {'prenom': forms.TextInput(attrs={'placeholder':'Marie'}), 'nom': forms.TextInput(attrs={'placeholder':'Durand'}), 'email': forms.EmailInput(attrs={'placeholder':'prenom.nom@example.fr', 'autocomplete':'email'}), 'telephone': forms.TextInput(attrs={'placeholder':'06 12 34 56 78', 'inputmode':'tel', 'pattern':'[0-9 +().-]{10,20}', 'title':'Exemple : 06 12 34 56 78'}), 'date_inscription': forms.DateInput(attrs={'type':'date'}), 'notes': forms.Textarea(attrs={'rows':3})}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.fields['club'].queryset = Club.objects.order_by('nom'); self._style_fields()

    def clean_nom(self):
        return normaliser_nom(self.cleaned_data.get('nom'))

    def clean_prenom(self):
        return normaliser_prenom(self.cleaned_data.get('prenom'))

    def clean_email(self):
        return normaliser_email(self.cleaned_data.get('email'))

    def clean_telephone(self):
        return normaliser_telephone(self.cleaned_data.get('telephone'))


class InscriptionActiviteForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = InscriptionActivite
        fields = ['activite','saison','date_debut','date_fin','active']
        widgets = {'date_debut': forms.DateInput(attrs={'type':'date'}), 'date_fin': forms.DateInput(attrs={'type':'date'})}
    def __init__(self,*args, adherent=None, **kwargs):
        self.adherent = adherent
        super().__init__(*args,**kwargs)
        self.fields['activite'].queryset = Activite.objects.filter(active=True).order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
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
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['club'].queryset = Club.objects.order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut')
        self.fields['activite'].queryset = Activite.objects.filter(active=True).order_by('nom')
        self.fields['date'].input_formats = ['%Y-%m-%d']
        self.fields['heure_debut'].input_formats = ['%H:%M', '%H:%M:%S']
        self.fields['heure_fin'].input_formats = ['%H:%M', '%H:%M:%S']

        lieux_rdv = LieuSeance.objects.filter(actif=True, type_lieu__in=['rendez_vous', 'mixte']).order_by('nom', 'commune')
        lieux_spot = LieuSeance.objects.filter(actif=True, type_lieu__in=['seance', 'mixte']).order_by('nom', 'commune')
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
            saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
            if saison_active:
                self.initial.setdefault('saison', saison_active)
            if lieux_rdv.count() == 1:
                self.initial.setdefault('lieu_rendez_vous_obj', lieux_rdv.first())
            if lieux_spot.count() == 1:
                self.initial.setdefault('lieu_seance_obj', lieux_spot.first())

        configurer_champ_adherents(self.fields['coachs'])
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
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['lieu_rendez_vous_obj'].queryset = LieuSeance.objects.filter(
            actif=True, type_lieu__in=['rendez_vous', 'mixte']
        ).order_by('nom', 'commune')
        self.fields['lieu_seance_obj'].queryset = LieuSeance.objects.filter(
            actif=True, type_lieu__in=['seance', 'mixte']
        ).order_by('nom', 'commune')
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
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.order_by('-date_debut')
        self.fields['activite'].queryset = Activite.objects.order_by('nom')
        configurer_champ_adherents(self.fields['coach'])
        self._style_fields()


class ImportGoogleContactsUploadForm(BootstrapFormMixin, forms.Form):
    club = forms.ModelChoiceField(queryset=Club.objects.none(), label='Association')
    fichier = forms.FileField(label='Fichier CSV Google Contacts')
    statut = forms.ChoiceField(label='Statut par défaut', choices=Adherent.STATUT_CHOICES, initial='actif')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.fields['club'].queryset = Club.objects.order_by('nom'); self._style_fields()
    def clean_fichier(self):
        f = self.cleaned_data['fichier']
        if not f.name.lower().endswith('.csv'):
            raise forms.ValidationError('Veuillez importer un fichier CSV.')
        return f


def extraire_contacts_google_csv(uploaded_file, club):
    raw = uploaded_file.read().decode('utf-8-sig', errors='replace')
    reader = csv.DictReader(io.StringIO(raw))
    rows = []
    for idx, row in enumerate(reader, start=1):
        prenom = (row.get('Given Name') or row.get('Prénom') or row.get('First Name') or '').strip()
        nom = (row.get('Family Name') or row.get('Nom') or row.get('Last Name') or '').strip()
        display = (row.get('Name') or row.get('Nom complet') or '').strip()
        if not prenom and not nom and display:
            parts = display.split()
            prenom = parts[0] if parts else ''
            nom = ' '.join(parts[1:]) if len(parts) > 1 else ''
        email = (row.get('E-mail 1 - Value') or row.get('Email 1 - Value') or row.get('E-mail Address') or row.get('Email') or '').strip()
        telephone = (row.get('Phone 1 - Value') or row.get('Téléphone 1 - Value') or row.get('Phone') or row.get('Téléphone') or '').strip()
        valide = bool(prenom or nom or email)
        doublon = bool(email and Adherent.objects.filter(club=club, email__iexact=email).exists())
        rows.append({'index': idx, 'prenom': prenom, 'nom': nom, 'email': email, 'telephone': telephone, 'valide': valide, 'doublon': doublon})
    return rows

# =============================================================================
# V7 - Inscriptions, conseil d'administration, événements, course nature
# =============================================================================
from .models import (
    FonctionConseilAdministration, MembreConseilAdministration, EvenementClub, ReponseEvenement, AccompagnantEvenement,
    CourseNature, ServiceCourseNature, BenevoleCourseNature,
)


class AdhesionSaisonForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = AdhesionSaison
        fields = ['adherent', 'saison', 'date_adhesion', 'date_fin', 'statut', 'commentaire']
        widgets = {
            'date_adhesion': forms.DateInput(attrs={'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'type': 'date'}),
            'commentaire': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Exemple : renouvellement en cours de saison, mutation, retour au club...'}),
        }

    def __init__(self, *args, recherche_adherent=None, **kwargs):
        super().__init__(*args, **kwargs)
        configurer_champ_adherents(self.fields['adherent'], recherche=recherche_adherent)
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut', 'club__nom')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
        if saison_active and not self.initial.get('saison') and not self.data.get('saison'):
            self.initial['saison'] = saison_active
            self.initial['date_adhesion'] = saison_active.date_debut
        self._style_fields()


class AdhesionSaisonFilterForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), required=False, label='Saison')
    statut = forms.ChoiceField(required=False, choices=[('', 'Tous')] + AdhesionSaison.STATUT_CHOICES, label='Statut')
    q = forms.CharField(required=False, label='Recherche', widget=forms.TextInput(attrs={'placeholder': 'Nom, prénom, email ou téléphone'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut', 'club__nom')
        self._style_fields()


class AdhesionGroupeSaisonChoixForm(BootstrapFormMixin, forms.Form):
    saison = forms.ModelChoiceField(queryset=SaisonSportive.objects.none(), label='Saison sportive')
    date_adhesion_defaut = forms.DateField(label="Date d'adhésion / réadhésion proposée", widget=forms.DateInput(attrs={'type': 'date'}))
    statut = forms.ChoiceField(label='Statut à appliquer', choices=AdhesionSaison.STATUT_CHOICES, initial='actif')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut', 'club__nom')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
        saison_pour_bornes = None
        saison_id = self.data.get('saison') or getattr(self.initial.get('saison'), 'pk', self.initial.get('saison', None))
        if saison_id:
            saison_pour_bornes = SaisonSportive.objects.filter(pk=saison_id).first()
        if saison_active and not self.initial.get('saison') and not self.data.get('saison'):
            self.initial['saison'] = saison_active
            self.initial['date_adhesion_defaut'] = saison_active.date_debut
            saison_pour_bornes = saison_active
        if saison_pour_bornes:
            self.fields['date_adhesion_defaut'].widget.attrs.update({
                'min': saison_pour_bornes.date_debut.isoformat(),
                'max': saison_pour_bornes.date_fin.isoformat(),
                'title': 'La date doit être comprise dans la saison sportive.',
            })
        self._style_fields()

    def clean(self):
        cleaned = super().clean()
        saison = cleaned.get('saison')
        d = cleaned.get('date_adhesion_defaut')
        if saison and d and not (saison.date_debut <= d <= saison.date_fin):
            raise forms.ValidationError("La date proposée doit être comprise dans la saison sportive.")
        return cleaned



class InscriptionActiviteGlobalForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = InscriptionActivite
        fields = ['adherent', 'activite', 'saison', 'date_debut', 'date_fin', 'active']
        widgets = {'date_debut': forms.DateInput(attrs={'type': 'date'}), 'date_fin': forms.DateInput(attrs={'type': 'date'})}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configurer_champ_adherents(self.fields['adherent'])
        self.fields['activite'].queryset = Activite.objects.order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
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
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.order_by('-date_debut')
        self.fields['activite'].queryset = Activite.objects.order_by('nom')
        configurer_champ_adherents(self.fields['adherent'])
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
        super().__init__(*args, **kwargs)
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut')
        self.fields['activite'].queryset = Activite.objects.filter(active=True).order_by('nom')

        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
        saison_pour_bornes = None
        saison_id = None
        if self.data.get('saison'):
            saison_id = self.data.get('saison')
        elif self.initial.get('saison'):
            saison_id = getattr(self.initial.get('saison'), 'pk', self.initial.get('saison'))

        if saison_id:
            saison_pour_bornes = SaisonSportive.objects.filter(pk=saison_id).first()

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


class FonctionConseilAdministrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = FonctionConseilAdministration
        fields = ['nom', 'description', 'ordre_affichage', 'active']
        widgets = {
            'nom': forms.TextInput(attrs={'placeholder': 'Exemple : Président, Trésorier, Responsable communication'}),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Précisez le rôle ou les responsabilités associées.'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class MembreConseilAdministrationForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MembreConseilAdministration
        fields = ['adherent', 'saison', 'fonctions', 'date_debut', 'date_fin', 'date_fin_reelle', 'mode_entree', 'statut_mandat', 'tiers_sortant', 'date_cooptation', 'date_validation_ag', 'a_valider_ag', 'actif', 'ordre_affichage', 'notes']
        widgets = {
            'fonctions': forms.CheckboxSelectMultiple(),
            'date_debut': forms.DateInput(attrs={'type': 'date'}),
            'date_fin': forms.DateInput(attrs={'type': 'date'}),
            'date_fin_reelle': forms.DateInput(attrs={'type': 'date'}),
            'date_cooptation': forms.DateInput(attrs={'type': 'date'}),
            'date_validation_ag': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Informations internes éventuelles.'}),
        }

    def __init__(self, *args, recherche_adherent=None, **kwargs):
        super().__init__(*args, **kwargs)
        configurer_champ_adherents(self.fields['adherent'], recherche=recherche_adherent)
        self.fields['adherent'].help_text = "Utilisez la recherche au-dessus du formulaire pour réduire la liste. Tri : NOM puis prénom."
        self.fields['saison'].queryset = SaisonSportive.objects.select_related('club').order_by('-date_debut', 'club__nom')
        self.fields['fonctions'].queryset = FonctionConseilAdministration.objects.filter(active=True).order_by('ordre_affichage', 'nom')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).order_by('-date_debut').first()
        if saison_active and not self.initial.get('saison') and not self.data.get('saison'):
            self.initial['saison'] = saison_active
            self.initial['date_debut'] = saison_active.date_debut
            self.initial['date_fin'] = saison_active.date_fin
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
        super().__init__(*args, **kwargs)
        self.fields['club'].queryset = Club.objects.order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.order_by('-date_debut')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).first()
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
        super().__init__(*args, **kwargs)
        self.fields['evenement'].queryset = EvenementClub.objects.order_by('-date_debut')
        configurer_champ_adherents(self.fields['adherent'])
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


class CourseNatureForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = CourseNature
        fields = ['club', 'saison', 'nom', 'date', 'lieu', 'description', 'repas_benevoles_prevu', 'demande_taille_tshirt', 'active']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'}), 'description': forms.Textarea(attrs={'rows': 4})}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['club'].queryset = Club.objects.order_by('nom')
        self.fields['saison'].queryset = SaisonSportive.objects.order_by('-date_debut')
        saison_active = SaisonSportive.objects.filter(active=True, cloturee=False).first()
        if saison_active and not self.initial.get('saison'):
            self.initial['club'] = saison_active.club
            self.initial['saison'] = saison_active
        self._style_fields()


class ServiceCourseNatureForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ServiceCourseNature
        fields = ['course', 'type_service', 'nom', 'description', 'capacite_souhaitee', 'ordre_affichage']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['course'].queryset = CourseNature.objects.order_by('-date', 'nom')
        if course:
            self.initial['course'] = course
        self._style_fields()


class BenevoleCourseNatureForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BenevoleCourseNature
        fields = ['course', 'service', 'adherent', 'prenom', 'nom', 'email', 'telephone', 'disponibilite', 'participe_repas', 'taille_tshirt', 'commentaire']
        widgets = {'commentaire': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['course'].queryset = CourseNature.objects.order_by('-date', 'nom')
        self.fields['service'].queryset = ServiceCourseNature.objects.select_related('course').order_by('course__date', 'ordre_affichage', 'type_service')
        configurer_champ_adherents(self.fields['adherent'])
        if course:
            self.initial['course'] = course
            self.fields['service'].queryset = course.services.order_by('ordre_affichage', 'type_service')
        self._style_fields()


class BenevoleCourseNaturePublicForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = BenevoleCourseNature
        fields = ['service', 'disponibilite', 'participe_repas', 'taille_tshirt', 'commentaire']
        widgets = {'commentaire': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        if course:
            self.fields['service'].queryset = course.services.order_by('ordre_affichage', 'type_service')
            if not course.repas_benevoles_prevu:
                self.fields.pop('participe_repas', None)
            if not course.demande_taille_tshirt:
                self.fields.pop('taille_tshirt', None)
        self._style_fields()

# =============================================================================
# V7.2 - Réponse adhérent aux sondages de séance
# =============================================================================
from .models import ReponseSondageSeance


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
