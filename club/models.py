import re
import secrets

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone




def generer_token_securise():
    """Génère un jeton aléatoire adapté aux liens publics."""
    return secrets.token_urlsafe(32)


def normaliser_prenom(valeur):
    valeur = (valeur or "").strip().lower()
    separateurs = ["-", " ", "’", "'"]
    resultat = ""
    nouveau_mot = True
    for caractere in valeur:
        if nouveau_mot and caractere.isalpha():
            resultat += caractere.upper()
            nouveau_mot = False
        else:
            resultat += caractere
        if caractere in separateurs:
            nouveau_mot = True
    return resultat


def normaliser_nom(valeur):
    return (valeur or "").strip().upper()


def normaliser_email(valeur):
    return (valeur or "").strip().lower()


def normaliser_telephone(valeur):
    valeur = (valeur or "").strip()
    if not valeur:
        return ""
    chiffres = re.sub(r"\D", "", valeur)
    if valeur.startswith("+33"):
        chiffres = "0" + chiffres[2:] if chiffres.startswith("33") else chiffres
    elif chiffres.startswith("33") and len(chiffres) == 11:
        chiffres = "0" + chiffres[2:]
    if len(chiffres) == 10 and chiffres.startswith("0"):
        return " ".join(chiffres[i:i+2] for i in range(0, 10, 2))
    return valeur


class Club(models.Model):
    organization = models.OneToOneField(
        "organizations.Organization",
        verbose_name="Organisation SaaS",
        on_delete=models.CASCADE,
        related_name="legacy_club",
        null=True,
        blank=True,
    )

           
    nom = models.CharField("Nom de l'association", max_length=150)
    sigle = models.CharField('Sigle', max_length=50, blank=True)
    description = models.TextField('Description', blank=True)
    adresse = models.CharField('Adresse', max_length=255, blank=True)
    complement_adresse = models.CharField("Complément d'adresse", max_length=255, blank=True)
    code_postal = models.CharField('Code postal', max_length=20, blank=True)
    ville = models.CharField('Ville', max_length=100, blank=True)
    pays = models.CharField('Pays', max_length=100, default='France')
    email = models.EmailField('Adresse email', blank=True)
    telephone = models.CharField('Téléphone', max_length=30, blank=True)
    site_web = models.URLField('Site web', blank=True)
    numero_association = models.CharField("Numéro d'association", max_length=100, blank=True)
    assurance = models.CharField('Assurance', max_length=150, blank=True)
    responsable_nom = models.CharField('Nom du responsable', max_length=100, blank=True)
    responsable_prenom = models.CharField('Prénom du responsable', max_length=100, blank=True)
    responsable_email = models.EmailField('Email du responsable', blank=True)
    responsable_telephone = models.CharField('Téléphone du responsable', max_length=30, blank=True)
    seuil_absence_jours = models.PositiveIntegerField("Seuil d'absence en jours", default=45)
    seuil_assiduite_faible = models.PositiveIntegerField(
        "Seuil d'assiduité faible en %",
        default=50,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    seuil_assiduite_alerte = models.PositiveIntegerField(
        "Seuil d'assiduité critique en %",
        default=30,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    export_json_active = models.BooleanField('Export JSON activé', default=True)
    export_csv_active = models.BooleanField('Export CSV activé', default=True)
    derniere_sauvegarde = models.DateTimeField('Dernière sauvegarde', null=True, blank=True)
    actif = models.BooleanField('Association active', default=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)
    date_modification = models.DateTimeField('Dernière modification', auto_now=True)

    class Meta:
        verbose_name = 'Association'
        verbose_name_plural = "Associations"
        ordering = ['nom']

    def __str__(self):
        return self.nom

    def clean(self):
        self.nom = (self.nom or "").strip()
        self.sigle = (self.sigle or "").strip()
        self.email = normaliser_email(self.email)
        self.telephone = normaliser_telephone(self.telephone)
        self.responsable_nom = normaliser_nom(self.responsable_nom)
        self.responsable_prenom = normaliser_prenom(self.responsable_prenom)
        self.responsable_email = normaliser_email(self.responsable_email)
        self.responsable_telephone = normaliser_telephone(self.responsable_telephone)
        if self.seuil_assiduite_alerte > self.seuil_assiduite_faible:
            raise ValidationError({
                "seuil_assiduite_alerte": (
                    "Le seuil critique doit être inférieur ou égal au seuil d'assiduité faible."
                )
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SaisonSportive(models.Model):
    club = models.ForeignKey(Club, verbose_name='Association', on_delete=models.CASCADE, related_name='saisons')
    nom = models.CharField('Nom de la saison', max_length=50, help_text='Exemple : 2025-2026')
    date_debut = models.DateField('Date de début de saison')
    date_fin = models.DateField('Date de fin de saison')
    active = models.BooleanField('Saison active', default=True)
    cloturee = models.BooleanField('Saison clôturée', default=False)
    date_cloture = models.DateTimeField('Date de clôture', null=True, blank=True)

    class Meta:
        verbose_name = 'Saison sportive'
        verbose_name_plural = 'Saisons sportives'
        ordering = ['-date_debut']
        indexes = [
            models.Index(fields=['club', 'active', 'cloturee']),
            models.Index(fields=['club', 'date_debut', 'date_fin']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['club', 'nom'], name='unique_saison_nom_par_club'),
            models.UniqueConstraint(fields=['club'], condition=Q(active=True, cloturee=False), name='unique_saison_active_non_cloturee_par_club'),
            models.CheckConstraint(condition=Q(date_fin__gt=models.F('date_debut')), name='saison_date_fin_apres_date_debut'),
            models.CheckConstraint(condition=~Q(active=True, cloturee=True), name='saison_cloturee_non_active'),
            models.CheckConstraint(
                condition=(Q(cloturee=False, date_cloture__isnull=True) | Q(cloturee=True, date_cloture__isnull=False)),
                name='saison_coherence_cloture',
            ),
        ]

    def __str__(self):
        return self.nom

    def clean(self):
        if self.date_debut and self.date_fin and self.date_fin <= self.date_debut:
            raise ValidationError('La date de fin de saison doit être postérieure à la date de début.')
        if self.active and self.cloturee:
            raise ValidationError('Une saison clôturée ne peut pas être active.')
        if not self.cloturee:
            self.date_cloture = None
        if self.active and not self.cloturee and self.club_id:
            qs = SaisonSportive.objects.filter(club=self.club, active=True, cloturee=False)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            if qs.exists():
                raise ValidationError('Une autre saison sportive est déjà active et non clôturée.')

    def save(self, *args, **kwargs):
        if self.cloturee:
            self.active = False
            if not self.date_cloture:
                self.date_cloture = timezone.now()
        self.full_clean()
        super().save(*args, **kwargs)


class Activite(models.Model):
    club = models.ForeignKey(
        Club,
        verbose_name='Association',
        on_delete=models.CASCADE,
        related_name='activites',
        null=True,
        blank=True,
    )
    nom = models.CharField("Nom de l'activité", max_length=100)
    description = models.TextField('Description', blank=True)
    message_sondage_par_defaut = models.TextField(
        'Message de sondage par défaut',
        blank=True,
        help_text='Texte facultatif ajouté aux sondages de cette activité.',
    )
    active = models.BooleanField('Activité active', default=True)

    class Meta:
        verbose_name = 'Activité'
        verbose_name_plural = 'Activités'
        ordering = ['nom']
        indexes = [models.Index(fields=['club', 'active', 'nom'])]
        constraints = [
            models.UniqueConstraint(
                fields=['club', 'nom'],
                name='unique_activite_nom_par_club',
            ),
        ]

    def __str__(self):
        return self.nom

    def clean(self):
        self.nom = (self.nom or '').strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class LieuSeance(models.Model):
    TYPE_CHOICES = [
        ('rendez_vous', 'Lieu de rendez-vous / point de rassemblement'),
        ('seance', 'Lieu réel de séance / spot / parcours'),
        ('mixte', 'Rendez-vous et séance au même endroit'),
    ]

    club = models.ForeignKey(
        Club,
        verbose_name='Association',
        on_delete=models.CASCADE,
        related_name='lieux_seance',
        null=True,
        blank=True,
    )
    nom = models.CharField('Nom du lieu', max_length=160)
    type_lieu = models.CharField('Type de lieu', max_length=20, choices=TYPE_CHOICES, default='mixte')
    adresse = models.CharField('Adresse ou précision courte', max_length=255, blank=True)
    commune = models.CharField('Commune', max_length=120, blank=True)
    precisions = models.TextField('Précisions utiles', blank=True)
    actif = models.BooleanField('Lieu actif', default=True)

    class Meta:
        verbose_name = 'Lieu de rendez-vous ou de séance'
        verbose_name_plural = 'Lieux de rendez-vous et de séance'
        ordering = ['nom', 'commune']
        indexes = [models.Index(fields=['club', 'actif', 'nom', 'commune'])]
        constraints = [
            models.UniqueConstraint(
                fields=['club', 'nom', 'commune', 'type_lieu'],
                name='unique_lieu_nom_commune_type_par_club',
            )
        ]

    def __str__(self):
        suffixe = f' — {self.commune}' if self.commune else ''
        return f'{self.nom}{suffixe}'

    def clean(self):
        self.nom = (self.nom or '').strip()
        self.commune = (self.commune or '').strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def libelle_court(self):
        parts = [self.nom]
        if self.commune:
            parts.append(self.commune)
        return ', '.join(parts)


class Adherent(models.Model):
    STATUT_CHOICES = [('actif', 'Actif'), ('invite', 'Invité'), ('archive', 'Archivé')]
    club = models.ForeignKey(Club, verbose_name='Association', on_delete=models.CASCADE, related_name='adherents')
    nom = models.CharField('Nom', max_length=100)
    prenom = models.CharField('Prénom', max_length=100)
    email = models.EmailField('Adresse email', blank=True)
    telephone = models.CharField('Téléphone', max_length=30, blank=True)
    statut = models.CharField('Statut', max_length=20, choices=STATUT_CHOICES, default='actif')
    date_inscription = models.DateField("Date de première adhésion connue", null=True, blank=True)
    notes = models.TextField('Notes internes', blank=True)

    class Meta:
        verbose_name = 'Adhérent'
        verbose_name_plural = 'Adhérents'
        ordering = ['nom', 'prenom']
        indexes = [models.Index(fields=['club', 'statut', 'nom', 'prenom']), models.Index(fields=['club', 'email'])]
        constraints = [models.UniqueConstraint(fields=['club', 'email'], condition=~Q(email=''), name='unique_email_adherent_par_club_si_renseigne')]

    def __str__(self):
        return f'{self.prenom} {self.nom}'

    def clean(self):
        self.nom = normaliser_nom(self.nom)
        self.prenom = normaliser_prenom(self.prenom)
        self.email = normaliser_email(self.email)
        self.telephone = normaliser_telephone(self.telephone)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def premiere_adhesion_connue(self):
        dates = []
        if self.date_inscription:
            dates.append(self.date_inscription)
        dates.extend(self.adhesions_saison.values_list('date_adhesion', flat=True))
        return min(dates) if dates else None

    def adhesion_pour_saison(self, saison):
        if not saison:
            return None
        return self.adhesions_saison.filter(saison=saison).first()

    def date_adhesion_pour_saison(self, saison):
        adhesion = self.adhesion_pour_saison(saison)
        return adhesion.date_adhesion if adhesion else None

    @property
    def peut_etre_supprime(self):
        return not self.presences.exists()

    def delete(self, *args, **kwargs):
        if not self.peut_etre_supprime:
            raise ValidationError('Suppression impossible : cet adhérent possède déjà des pointages. Archivez-le.')
        return super().delete(*args, **kwargs)



class AdhesionSaison(models.Model):
    """Appartenance administrative d'une personne à une association pour une saison.

    Ce modèle est volontairement indépendant des inscriptions aux activités :
    une personne peut appartenir à l'association sans pratiquer d'activité.
    Les profils sont génériques afin de convenir aux associations sportives,
    culturelles, sociales, caritatives ou de loisirs.
    """

    STATUT_CHOICES = [
        ('actif', 'Adhésion active'),
        ('non_renouvele', 'Non renouvelé'),
        ('suspendu', 'Suspendu'),
        ('termine', 'Adhésion terminée'),
    ]

    PROFIL_CHOICES = [
        ('membre', 'Membre / adhérent'),
        ('pratiquant', 'Membre pratiquant'),
        ('soutien', 'Membre de soutien'),
        ('benevole', 'Bénévole'),
        ('dirigeant', 'Dirigeant / responsable'),
        ('ponctuel', 'Participant ponctuel'),
        ('invite', 'Invité / séance découverte'),
        ('autre', 'Autre profil'),
    ]

    PROFILS_HORS_STATISTIQUES_PAR_DEFAUT = {'ponctuel', 'invite', 'soutien'}

    adherent = models.ForeignKey(
        Adherent, verbose_name='Personne', on_delete=models.CASCADE,
        related_name='adhesions_saison',
    )
    saison = models.ForeignKey(
        SaisonSportive, verbose_name='Saison / exercice', on_delete=models.CASCADE,
        related_name='adhesions',
    )
    date_adhesion = models.DateField("Date d'adhésion, renouvellement ou réadhésion")
    date_fin = models.DateField("Date de fin d'adhésion", null=True, blank=True)
    statut = models.CharField(
        'Statut administratif', max_length=30,
        choices=STATUT_CHOICES, default='actif',
    )
    profil = models.CharField(
        'Profil dans l’association', max_length=30,
        choices=PROFIL_CHOICES, default='membre',
        help_text=(
            "Le profil décrit le lien avec l’association, indépendamment "
            "des activités éventuellement pratiquées."
        ),
    )
    inclure_statistiques = models.BooleanField(
        'Inclure dans les statistiques régulières',
        default=True,
        help_text=(
            "Décochez pour les participants ponctuels, invités, membres de "
            "soutien ou toute personne à exclure des indicateurs réguliers."
        ),
    )
    commentaire = models.TextField('Commentaire', blank=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)
    date_modification = models.DateTimeField('Dernière modification', auto_now=True)

    class Meta:
        verbose_name = 'Adhésion saisonnière'
        verbose_name_plural = 'Adhésions saisonnières'
        ordering = ['-saison__date_debut', 'adherent__nom', 'adherent__prenom']
        indexes = [
            models.Index(fields=['saison', 'statut', 'profil'], name='adh_sais_stat_prof_idx'),
            models.Index(fields=['saison', 'inclure_statistiques'], name='club_adh_saison_stats_idx'),
            models.Index(fields=['date_adhesion']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['adherent', 'saison'],
                name='unique_adhesion_adherent_saison',
            ),
            models.CheckConstraint(
                condition=(
                    Q(date_fin__isnull=True)
                    | Q(date_fin__gte=models.F('date_adhesion'))
                ),
                name='adhesion_date_fin_apres_date_adhesion',
            ),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.saison} - {self.get_profil_display()}'

    @property
    def date_fin_effective(self):
        return self.date_fin or self.saison.date_fin

    @property
    def est_active(self):
        return self.statut == 'actif'

    def adhesion_precedente(self):
        """Retourne la dernière adhésion antérieure dans la même association."""
        if not self.adherent_id or not self.saison_id:
            return None
        return (
            AdhesionSaison.objects
            .filter(
                adherent=self.adherent,
                saison__club=self.saison.club,
                saison__date_debut__lt=self.saison.date_debut,
            )
            .select_related('saison')
            .order_by('-saison__date_debut')
            .first()
        )

    def saison_precedente(self):
        if not self.saison_id:
            return None
        return (
            SaisonSportive.objects
            .filter(
                club=self.saison.club,
                date_debut__lt=self.saison.date_debut,
            )
            .order_by('-date_debut')
            .first()
        )

    @property
    def type_adhesion(self):
        """Nature historique calculée : nouvelle, renouvellement ou réadhésion."""
        precedente = self.adhesion_precedente()
        if precedente is None:
            return 'nouvelle'
        saison_precedente = self.saison_precedente()
        if saison_precedente and precedente.saison_id == saison_precedente.id:
            return 'renouvellement'
        return 'readhesion'

    @property
    def libelle_type_adhesion(self):
        return {
            'nouvelle': 'Nouvelle adhésion',
            'renouvellement': 'Renouvellement',
            'readhesion': 'Réadhésion après interruption',
        }[self.type_adhesion]

    @property
    def est_participant_ponctuel(self):
        return self.profil in {'ponctuel', 'invite'}

    def clean(self):
        if (
            self.adherent_id and self.saison_id
            and self.adherent.club_id != self.saison.club_id
        ):
            raise ValidationError(
                "La personne et la saison doivent appartenir à la même association."
            )
        if self.saison_id and not self.date_adhesion:
            self.date_adhesion = self.saison.date_debut
        if self.date_adhesion and self.saison_id:
            if not (self.saison.date_debut <= self.date_adhesion <= self.saison.date_fin):
                raise ValidationError(
                    "La date doit être comprise dans la saison / l’exercice."
                )
        if self.date_fin:
            if self.date_adhesion and self.date_fin < self.date_adhesion:
                raise ValidationError(
                    "La date de fin ne peut pas être antérieure à la date d’adhésion."
                )
            if self.saison_id and self.date_fin > self.saison.date_fin:
                raise ValidationError(
                    "La date de fin ne peut pas dépasser la fin de saison."
                )

    def save(self, *args, **kwargs):
        if not self.date_adhesion and self.saison_id:
            self.date_adhesion = self.saison.date_debut
        # Pour un profil ponctuel/invité/soutien nouvellement créé, l'exclusion
        # des statistiques est le choix prudent. Une modification explicite
        # reste possible ensuite.
        if self._state.adding and self.profil in self.PROFILS_HORS_STATISTIQUES_PAR_DEFAUT:
            self.inclure_statistiques = False
        self.full_clean()
        super().save(*args, **kwargs)
        if self.adherent_id and self.date_adhesion:
            adherent = self.adherent
            if not adherent.date_inscription or self.date_adhesion < adherent.date_inscription:
                Adherent.objects.filter(pk=adherent.pk).update(
                    date_inscription=self.date_adhesion
                )
                adherent.date_inscription = self.date_adhesion


class InscriptionActivite(models.Model):
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.CASCADE, related_name='inscriptions_activites')
    activite = models.ForeignKey(Activite, verbose_name='Activité', on_delete=models.CASCADE, related_name='inscriptions')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.CASCADE, related_name='inscriptions_activites')
    date_debut = models.DateField("Date de début d'activité", blank=True, null=True)
    date_fin = models.DateField("Date de fin d'activité", null=True, blank=True)
    active = models.BooleanField('Inscription active', default=True)

    class Meta:
        verbose_name = 'Inscription à une activité'
        verbose_name_plural = 'Inscriptions aux activités'
        ordering = ['adherent__nom', 'adherent__prenom', 'activite__nom', 'saison__nom']
        indexes = [models.Index(fields=['adherent', 'saison', 'active']), models.Index(fields=['activite', 'saison', 'active', 'date_debut'])]
        constraints = [
            models.UniqueConstraint(
                fields=['adherent', 'activite', 'saison'],
                name='unique_inscription_adherent_activite_saison',
            ),
            models.CheckConstraint(
                condition=Q(date_fin__isnull=True) | Q(date_fin__gte=models.F('date_debut')),
                name='inscription_date_fin_apres_date_debut',
            ),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.activite} - {self.saison}'

    @property
    def date_fin_effective(self):
        return self.date_fin or self.saison.date_fin

    def clean(self):
        if not self.date_debut and self.saison_id:
            date_adhesion = None
            if self.adherent_id:
                adhesion = AdhesionSaison.objects.filter(adherent=self.adherent, saison=self.saison).first()
                date_adhesion = adhesion.date_adhesion if adhesion else None
            self.date_debut = date_adhesion or self.saison.date_debut
        if self.saison_id and self.saison.cloturee:
            raise ValidationError('Impossible de modifier une inscription sur une saison clôturée.')
        if self.adherent_id and self.saison_id and self.adherent.club_id != self.saison.club_id:
            raise ValidationError("L'adhérent et la saison doivent appartenir à la même association.")
        if self.active and self.activite_id and not self.activite.active:
            raise ValidationError('Impossible de créer une inscription active sur une activité inactive.')
        if self.date_debut and self.saison_id:
            date_min = self.saison.date_debut
            if self.adherent_id:
                adhesion = AdhesionSaison.objects.filter(adherent=self.adherent, saison=self.saison).first()
                if adhesion:
                    date_min = max(date_min, adhesion.date_adhesion)
            if self.date_debut < date_min or self.date_debut > self.saison.date_fin:
                raise ValidationError("La date de début d'activité doit être comprise entre la date d'adhésion/réadhésion club et la fin de saison.")
        if self.date_fin:
            if self.date_debut and self.date_fin < self.date_debut:
                raise ValidationError("La date de fin d'activité ne peut pas être antérieure au début.")
            if self.saison_id and self.date_fin > self.saison.date_fin:
                raise ValidationError("La date de fin d'activité ne peut pas dépasser la fin de saison.")

    def save(self, *args, **kwargs):
        if not self.date_debut and self.saison_id:
            date_adhesion = None
            if self.adherent_id:
                adhesion = AdhesionSaison.objects.filter(adherent=self.adherent, saison=self.saison).first()
                date_adhesion = adhesion.date_adhesion if adhesion else None
            self.date_debut = date_adhesion or self.saison.date_debut
        self.full_clean()
        super().save(*args, **kwargs)

    def est_valide_a_la_date(self, date_seance):
        return bool(self.active and self.date_debut <= date_seance <= self.date_fin_effective and self.saison.date_debut <= date_seance <= self.saison.date_fin)

    def presences_statistiques_qs(self):
        """Présences qui rendent l'inscription historisée.

        Si une présence existe pour cet adhérent, cette activité et cette saison,
        l'inscription ne doit plus être supprimée physiquement : elle participe
        aux statistiques et à l'historique du club.
        """
        return Presence.objects.filter(
            adherent=self.adherent,
            seance__activite=self.activite,
            seance__saison=self.saison,
            seance__annulee=False,
        )

    @property
    def nombre_presences_statistiques(self):
        return self.presences_statistiques_qs().count()

    @property
    def peut_etre_supprimee(self):
        return self.nombre_presences_statistiques == 0

    def retirer_de_l_activite(self, date_retrait=None):
        """Retire l'adhérent de l'activité sans casser les statistiques.

        - Aucune présence statistique : suppression physique de l'inscription.
        - Présences existantes : conservation de l'inscription, passage en inactive
          et renseignement d'une date de fin.

        Retourne ``'supprimee'`` ou ``'cloturee'``.
        """
        if self.peut_etre_supprimee:
            self.delete()
            return 'supprimee'

        if date_retrait is None:
            date_retrait = timezone.localdate()
        if date_retrait < self.date_debut:
            date_retrait = self.date_debut
        if date_retrait > self.saison.date_fin:
            date_retrait = self.saison.date_fin

        self.active = False
        self.date_fin = date_retrait
        self.save()
        return 'cloturee'


class Seance(models.Model):
    MOTIF_ANNULATION_CHOICES = [
        ('', '—'), ('meteo', 'Météo'), ('coach_indisponible', 'Coach indisponible'),
        ('securite', 'Sécurité / alerte officielle'), ('effectif_insuffisant', 'Effectif insuffisant'),
        ('contrainte_club', 'Événement ou contrainte club'), ('autre', 'Autre motif'),
    ]
    club = models.ForeignKey(Club, verbose_name='Association', on_delete=models.CASCADE, related_name='seances')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.CASCADE, related_name='seances')
    activite = models.ForeignKey(Activite, verbose_name='Activité', on_delete=models.CASCADE, related_name='seances')
    coachs = models.ManyToManyField(Adherent, verbose_name='Coachs', blank=True, related_name='seances_coachees')
    date = models.DateField('Date de la séance')
    heure_debut = models.TimeField('Heure de début', null=True, blank=True)
    heure_fin = models.TimeField('Heure de fin', null=True, blank=True)
    lieu = models.CharField('Lieu', max_length=255, blank=True, help_text='Ancien champ lieu, conservé pour compatibilité.')
    lieu_rendez_vous_obj = models.ForeignKey(
        LieuSeance,
        verbose_name='Lieu de rendez-vous enregistré',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='seances_rendez_vous',
        limit_choices_to=Q(actif=True),
    )
    lieu_seance_obj = models.ForeignKey(
        LieuSeance,
        verbose_name='Lieu de séance / spot enregistré',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='seances_spot',
        limit_choices_to=Q(actif=True),
    )
    lieu_rendez_vous = models.CharField(
        'Lieu de rendez-vous',
        max_length=255,
        blank=True,
        help_text="Exemple : Château d'eau, Le Croisic.",
    )
    lieu_seance = models.CharField(
        'Lieu de la séance / spot',
        max_length=255,
        blank=True,
        help_text='Peut être différent du lieu de rendez-vous.',
    )
    precisions_lieu = models.TextField(
        'Précisions sur le lieu ou le parcours',
        blank=True,
        help_text='Exemple : parcours côtier, terrain humide, stationnement conseillé.',
    )
    pique_nique_possible = models.BooleanField('Pique-nique possible après la sortie', default=False)
    precisions_sondage = models.TextField(
        'Précisions à ajouter au message WhatsApp',
        blank=True,
        help_text='Informations libres à inclure dans le sondage.',
    )
    annulee = models.BooleanField('Séance annulée', default=False)
    motif_annulation = models.CharField("Motif d'annulation", max_length=50, choices=MOTIF_ANNULATION_CHOICES, blank=True)
    commentaire_annulation = models.TextField("Commentaire d'annulation", blank=True)
    date_annulation = models.DateTimeField("Date d'annulation", null=True, blank=True)
    cloturee = models.BooleanField('Séance clôturée', default=False)
    date_cloture = models.DateTimeField('Date de clôture', null=True, blank=True)

    class Meta:
        verbose_name = 'Séance'
        verbose_name_plural = 'Séances'
        ordering = ['-date', '-heure_debut']
        indexes = [
            models.Index(fields=['club', 'saison', 'date']), models.Index(fields=['club', 'cloturee', 'annulee', 'date']),
            models.Index(fields=['club', 'annulee', 'motif_annulation']), models.Index(fields=['activite', 'date']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['club', 'saison', 'activite', 'date', 'heure_debut'],
                condition=Q(heure_debut__isnull=False),
                name='unique_seance_par_creneau_avec_heure',
            ),
            models.UniqueConstraint(
                fields=['club', 'saison', 'activite', 'date'],
                condition=Q(heure_debut__isnull=True),
                name='unique_seance_sans_heure',
            ),
            models.CheckConstraint(
                condition=(
                    Q(heure_fin__isnull=True)
                    | Q(heure_debut__isnull=True)
                    | Q(heure_fin__gt=models.F('heure_debut'))
                ),
                name='seance_heure_fin_apres_debut',
            ),
        ]

    def __str__(self):
        return f'{self.activite} - {self.date}'

    def clean(self):
        if self.saison_id and self.saison.cloturee:
            raise ValidationError('Impossible de créer ou modifier une séance sur une saison clôturée.')
        if self.date and self.saison_id and not (self.saison.date_debut <= self.date <= self.saison.date_fin):
            raise ValidationError('La date de séance doit être comprise dans la saison sportive.')
        if self.club_id and self.saison_id and self.saison.club_id != self.club_id:
            raise ValidationError("La saison sélectionnée n'appartient pas à cette association.")
        if self.club_id and self.activite_id and self.activite.club_id != self.club_id:
            raise ValidationError("L'activité sélectionnée n'appartient pas à cette association.")
        if self.club_id and self.lieu_rendez_vous_obj_id and self.lieu_rendez_vous_obj.club_id != self.club_id:
            raise ValidationError("Le lieu de rendez-vous n'appartient pas à cette association.")
        if self.club_id and self.lieu_seance_obj_id and self.lieu_seance_obj.club_id != self.club_id:
            raise ValidationError("Le lieu de séance n'appartient pas à cette association.")
        if self.heure_debut and self.heure_fin and self.heure_fin <= self.heure_debut:
            raise ValidationError('L’heure de fin doit être postérieure à l’heure de début.')
        if self.annulee and not self.motif_annulation:
            raise ValidationError("Un motif d'annulation est obligatoire pour une séance annulée.")

    def save(self, *args, **kwargs):
        # Les lieux sélectionnés sont la source principale.
        # On resynchronise toujours les champs texte pour éviter qu'une ancienne
        # valeur reste affichée après modification du lieu de rendez-vous ou du spot.
        if self.lieu_rendez_vous_obj_id:
            self.lieu_rendez_vous = self.lieu_rendez_vous_obj.libelle_court
        if self.lieu_seance_obj_id:
            self.lieu_seance = self.lieu_seance_obj.libelle_court
        if self.annulee:
            if not self.date_annulation:
                self.date_annulation = timezone.now()
        else:
            self.motif_annulation = ''
            self.commentaire_annulation = ''
            self.date_annulation = None
        if self.cloturee:
            if not self.date_cloture:
                self.date_cloture = timezone.now()
        else:
            self.date_cloture = None
        self.full_clean()
        super().save(*args, **kwargs)

    def adherents_a_pointer(self):
        """Personnes éligibles aux séances régulières et aux statistiques.

        L'appartenance à l'association et l'inscription à l'activité sont deux
        conditions distinctes. Les profils ponctuels ou explicitement exclus
        des statistiques ne sont pas proposés dans le pointage régulier.
        """
        return (
            Adherent.objects
            .filter(
                club=self.club,
                statut='actif',
                adhesions_saison__saison=self.saison,
                adhesions_saison__statut='actif',
                adhesions_saison__inclure_statistiques=True,
                inscriptions_activites__activite=self.activite,
                inscriptions_activites__saison=self.saison,
                inscriptions_activites__active=True,
                inscriptions_activites__date_debut__lte=self.date,
            )
            .filter(
                Q(inscriptions_activites__date_fin__isnull=True)
                | Q(inscriptions_activites__date_fin__gte=self.date)
            )
            .distinct()
            .order_by('nom', 'prenom')
        )

    @property
    def lieu_rendez_vous_effectif(self):
        if self.lieu_rendez_vous_obj_id:
            return self.lieu_rendez_vous_obj.libelle_court
        return self.lieu_rendez_vous or self.lieu or 'à préciser'

    @property
    def lieu_seance_effectif(self):
        if self.lieu_seance_obj_id:
            return self.lieu_seance_obj.libelle_court
        return self.lieu_seance or self.lieu or self.lieu_rendez_vous or 'à préciser'

    def suggestion_sondage_activite(self):
        if self.activite_id:
            return self.activite.message_sondage_par_defaut or ''
        return ''

    def message_whatsapp_sondage(self):
        jours = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
        jour = jours[self.date.weekday()] if self.date else ''
        date_txt = self.date.strftime('%d/%m/%Y') if self.date else 'date à préciser'
        heure_txt = self.heure_debut.strftime('%Hh%M') if self.heure_debut else 'heure à préciser'
        lignes = [
            f"Bonjour à toutes et à tous,",
            "",
            f"Sondage pour la séance : {self.activite.nom if self.activite_id else 'activité à préciser'}",
            f"Date : {jour} {date_txt}",
            f"Heure : {heure_txt}",
            f"Lieu de rendez-vous : {self.lieu_rendez_vous_effectif}",
            f"Lieu réel de séance / spot : {self.lieu_seance_effectif}",
        ]
        if self.precisions_lieu:
            lignes.extend(['', f"Précisions lieu/parcours : {self.precisions_lieu}"])
        suggestion = self.suggestion_sondage_activite()
        if suggestion:
            lignes.extend(['', suggestion])
        if self.pique_nique_possible:
            lignes.extend(['', 'Possibilité de pique-nique à l’issue de la sortie. Merci de le préciser dans votre réponse.'])
        if self.precisions_sondage:
            lignes.extend(['', self.precisions_sondage])
        lignes.extend(['', 'Merci de répondre via votre lien personnel : Oui / Non.'])
        return '\n'.join(lignes)


class Presence(models.Model):
    STATUT_CHOICES = [('present', 'Présent'), ('absent', 'Absent'), ('excuse', 'Excusé'), ('non_concerne', 'Non concerné')]
    seance = models.ForeignKey(Seance, verbose_name='Séance', on_delete=models.PROTECT, related_name='presences')
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.PROTECT, related_name='presences')
    statut = models.CharField('Statut de présence', max_length=20, choices=STATUT_CHOICES, default='absent')
    commentaire = models.CharField('Commentaire', max_length=255, blank=True)
    date_pointage = models.DateTimeField('Date de pointage', auto_now=True)

    class Meta:
        verbose_name = 'Présence'
        verbose_name_plural = 'Présences'
        ordering = ['seance__date', 'adherent__nom', 'adherent__prenom']
        indexes = [models.Index(fields=['seance', 'statut']), models.Index(fields=['adherent', 'statut']), models.Index(fields=['date_pointage'])]
        constraints = [models.UniqueConstraint(fields=['seance', 'adherent'], name='unique_presence_par_seance_adherent')]

    def __str__(self):
        return f'{self.adherent} - {self.seance} - {self.statut}'

    def clean(self):
        if self.seance_id and self.seance.annulee:
            raise ValidationError('Impossible de pointer une séance annulée.')
        if self.seance_id and self.seance.cloturee:
            raise ValidationError('Impossible de modifier une présence sur une séance clôturée.')
        if self.seance_id and self.adherent_id:
            if self.adherent.club_id != self.seance.club_id:
                raise ValidationError("L'adhérent et la séance doivent appartenir à la même association.")
            ok = InscriptionActivite.objects.filter(
                adherent=self.adherent, activite=self.seance.activite, saison=self.seance.saison,
                active=True, date_debut__lte=self.seance.date,
            ).filter(Q(date_fin__isnull=True) | Q(date_fin__gte=self.seance.date)).exists()
            if not ok:
                raise ValidationError("Cet adhérent n'est pas inscrit à cette activité à la date de la séance.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ReponseSondageSeance(models.Model):
    """Réponse simple d'un adhérent au sondage d'une séance.

    Côté adhérent, on reste volontairement convivial : Oui / Non.
    Côté responsable, ces réponses préremplissent seulement le pointage,
    qui reste modifiable jusqu'à la clôture de la séance.
    """

    REPONSE_CHOICES = [
        ('en_attente', 'Sans réponse'),
        ('oui', 'Oui, je participe'),
        ('non', 'Non, pas cette fois'),
    ]

    COVOITURAGE_CHOICES = [
        ('aucun', 'Pas de covoiturage'),
        ('propose', 'Je peux covoiturer'),
        ('cherche', 'Je cherche un covoiturage'),
    ]

    seance = models.ForeignKey(
        Seance,
        verbose_name='Séance',
        on_delete=models.CASCADE,
        related_name='reponses_sondage',
    )
    adherent = models.ForeignKey(
        Adherent,
        verbose_name='Adhérent',
        on_delete=models.CASCADE,
        related_name='reponses_sondage_seance',
    )
    token = models.CharField(
        'Jeton sécurisé',
        max_length=64,
        unique=True,
        default=generer_token_securise,
        editable=False,
    )
    reponse = models.CharField('Réponse', max_length=20, choices=REPONSE_CHOICES, default='en_attente')
    covoiturage = models.CharField('Covoiturage', max_length=20, choices=COVOITURAGE_CHOICES, default='aucun')
    places_covoiturage = models.PositiveIntegerField('Places proposées', null=True, blank=True)
    lieu_depart_covoiturage = models.CharField('Lieu de départ souhaité/proposé', max_length=160, blank=True)
    participe_pique_nique = models.BooleanField('Participe au pique-nique', default=False)
    commentaire = models.TextField('Commentaire', blank=True)
    date_reponse = models.DateTimeField('Date de réponse', null=True, blank=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)
    date_modification = models.DateTimeField('Dernière modification', auto_now=True)

    class Meta:
        verbose_name = 'Réponse sondage séance'
        verbose_name_plural = 'Réponses sondages séances'
        ordering = ['seance__date', 'adherent__nom', 'adherent__prenom']
        indexes = [
            models.Index(fields=['seance', 'reponse']),
            models.Index(fields=['adherent', 'reponse']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['seance', 'adherent'], name='unique_reponse_sondage_seance_adherent'),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.seance} - {self.get_reponse_display()}'

    def clean(self):
        if self.seance_id and self.seance.annulee:
            raise ValidationError("Impossible de répondre au sondage d'une séance annulée.")
        if self.seance_id and self.seance.cloturee:
            raise ValidationError("Impossible de modifier le sondage d'une séance clôturée.")
        if self.seance_id and self.adherent_id:
            if self.adherent.club_id != self.seance.club_id:
                raise ValidationError("L'adhérent et la séance doivent appartenir à la même association.")
            ok = InscriptionActivite.objects.filter(
                adherent=self.adherent,
                activite=self.seance.activite,
                saison=self.seance.saison,
                active=True,
                date_debut__lte=self.seance.date,
            ).filter(Q(date_fin__isnull=True) | Q(date_fin__gte=self.seance.date)).exists()
            if not ok:
                raise ValidationError("Cet adhérent n'est pas éligible au sondage de cette séance.")
        if self.covoiturage != 'propose':
            self.places_covoiturage = None

    def save(self, *args, **kwargs):
        if self.reponse != 'en_attente' and not self.date_reponse:
            self.date_reponse = timezone.now()
        if self.reponse == 'en_attente':
            self.date_reponse = None
        if self.seance_id and not self.seance.pique_nique_possible:
            self.participe_pique_nique = False
        self.full_clean()
        with transaction.atomic():
            super().save(*args, **kwargs)
            self.synchroniser_presence_previsionnelle()

    def synchroniser_presence_previsionnelle(self):
        if not self.seance_id or not self.adherent_id or self.seance.annulee or self.seance.cloturee:
            return
        if self.reponse not in ('oui', 'non'):
            return
        statut = 'present' if self.reponse == 'oui' else 'excuse'
        commentaire = 'Prérempli depuis réponse sondage : Oui' if self.reponse == 'oui' else 'Prérempli depuis réponse sondage : Non'
        Presence.objects.get_or_create(
            seance=self.seance,
            adherent=self.adherent,
            defaults={'statut': statut, 'commentaire': commentaire},
        )


class ConfigurationGouvernance(models.Model):
    """Paramètres de gouvernance propres à chaque association SaaS.

    Aucune règle de renouvellement n'est imposée : l'association choisit le
    fonctionnement prévu par ses statuts. Le mode ``aucun`` convient aux
    structures qui ne gèrent ni sièges ni renouvellement cyclique.
    """

    MODE_RENOUVELLEMENT_CHOICES = [
        ('aucun', 'Aucun cycle automatique'),
        ('integral', 'Renouvellement intégral'),
        ('tiers', 'Renouvellement par tiers'),
        ('moitie', 'Renouvellement par moitié'),
        ('colleges', 'Renouvellement par collèges'),
        ('personnalise', 'Règle personnalisée'),
    ]

    club = models.OneToOneField(
        Club,
        verbose_name='Association',
        on_delete=models.CASCADE,
        related_name='configuration_gouvernance',
    )
    mode_renouvellement = models.CharField(
        'Mode de renouvellement',
        max_length=20,
        choices=MODE_RENOUVELLEMENT_CHOICES,
        default='aucun',
    )
    duree_mandat_annees = models.PositiveSmallIntegerField(
        'Durée indicative des mandats (années)',
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    gestion_sieges = models.BooleanField(
        'Gérer des sièges distincts',
        default=False,
        help_text='Active le suivi des sièges, vacances et reliquats de mandat.',
    )
    cooptation_autorisee = models.BooleanField('Cooptation autorisée', default=True)
    ratification_cooptation_obligatoire = models.BooleanField(
        'Ratification de la cooptation obligatoire en AG',
        default=True,
    )
    libelle_instance = models.CharField(
        "Nom de l'instance",
        max_length=100,
        default="Conseil d'administration",
        help_text='Exemples : Conseil d’administration, Comité directeur, Bureau.',
    )
    regle_personnalisee = models.TextField(
        'Règle personnalisée',
        blank=True,
        help_text='Description libre des règles prévues par les statuts.',
    )
    actif = models.BooleanField('Module de gouvernance actif', default=True)

    class Meta:
        verbose_name = 'Configuration de gouvernance'
        verbose_name_plural = 'Configurations de gouvernance'

    def __str__(self):
        return f'{self.club} — {self.get_mode_renouvellement_display()}'


class FonctionConseilAdministration(models.Model):
    """Fonction configurable et cloisonnée par association."""

    club = models.ForeignKey(
        Club,
        verbose_name='Association',
        on_delete=models.CASCADE,
        related_name='fonctions_gouvernance',
        null=True,
        blank=True,
        help_text='Vide uniquement pour les anciennes données à reclasser.',
    )
    nom = models.CharField('Nom de la fonction', max_length=80)
    description = models.TextField('Description', blank=True)
    ordre_affichage = models.PositiveIntegerField("Ordre d'affichage", default=100)
    active = models.BooleanField('Fonction active', default=True)

    class Meta:
        verbose_name = "Fonction de gouvernance"
        verbose_name_plural = "Fonctions de gouvernance"
        ordering = ['ordre_affichage', 'nom']
        constraints = [
            models.UniqueConstraint(
                fields=['club', 'nom'],
                condition=Q(club__isnull=False),
                name='uniq_fonction_gouv_club_nom',
            ),
        ]
        indexes = [models.Index(fields=['club', 'active', 'ordre_affichage'])]

    def __str__(self):
        return self.nom

    def clean(self):
        self.nom = (self.nom or '').strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SiegeConseilAdministration(models.Model):
    """Siège facultatif, indépendant de la personne et de ses fonctions."""

    club = models.ForeignKey(
        Club,
        verbose_name='Association',
        on_delete=models.CASCADE,
        related_name='sieges_gouvernance',
    )
    reference = models.CharField('Référence du siège', max_length=50)
    libelle = models.CharField('Libellé', max_length=120, blank=True)
    groupe_renouvellement = models.CharField(
        'Groupe de renouvellement',
        max_length=50,
        blank=True,
        help_text='Exemples : Tiers A, Collège membres, Groupe 2027. Facultatif.',
    )
    date_debut_mandat = models.DateField('Début du mandat du siège', null=True, blank=True)
    date_fin_mandat = models.DateField('Fin du mandat du siège', null=True, blank=True)
    actif = models.BooleanField('Siège actif', default=True)
    notes = models.TextField('Notes', blank=True)

    class Meta:
        verbose_name = 'Siège de gouvernance'
        verbose_name_plural = 'Sièges de gouvernance'
        ordering = ['reference']
        constraints = [
            models.UniqueConstraint(fields=['club', 'reference'], name='uniq_siege_gouv_club_ref'),
            models.CheckConstraint(
                condition=Q(date_fin_mandat__isnull=True) | Q(date_debut_mandat__isnull=True) | Q(date_fin_mandat__gte=models.F('date_debut_mandat')),
                name='siege_gouv_fin_apres_debut',
            ),
        ]
        indexes = [models.Index(fields=['club', 'actif', 'groupe_renouvellement'])]

    def __str__(self):
        return self.libelle or self.reference

    @property
    def est_vacant(self):
        return not self.occupations.filter(actif=True).exists()


class MembreConseilAdministration(models.Model):
    MODE_ENTREE_CHOICES = [
        ('elu', 'Élu'),
        ('reelu', 'Réélu'),
        ('coopte', 'Coopté'),
        ('nomme', 'Nommé'),
        ('invite_permanent', 'Invité permanent'),
    ]
    MODE_SORTIE_CHOICES = [
        ('', '—'),
        ('fin_mandat', 'Fin de mandat'),
        ('demission', 'Démission'),
        ('deces', 'Décès'),
        ('revocation', 'Révocation'),
        ('perte_qualite', 'Perte de la qualité requise'),
        ('non_ratification', 'Cooptation non ratifiée'),
        ('autre', 'Autre'),
    ]
    STATUT_MANDAT_CHOICES = [
        ('en_cours', 'En cours'),
        ('sortant', 'Sortant'),
        ('renouvele', 'Renouvelé'),
        ('a_valider_ag', 'À valider en AG'),
        ('termine', 'Terminé'),
    ]
    STATUT_RATIFICATION_CHOICES = [
        ('non_concerne', 'Non concerné'),
        ('provisoire', 'Cooptation provisoire — à ratifier'),
        ('ratifiee', 'Ratifiée par l’AG'),
        ('refusee', 'Non ratifiée par l’AG'),
    ]
    TIERS_CHOICES = [
        ('', '—'),
        ('tiers_1', 'Tiers 1'),
        ('tiers_2', 'Tiers 2'),
        ('tiers_3', 'Tiers 3'),
    ]

    adherent = models.ForeignKey(Adherent, verbose_name='Personne', on_delete=models.PROTECT, related_name='mandats_conseil')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison / exercice', on_delete=models.PROTECT, related_name='membres_conseil')
    siege = models.ForeignKey(
        SiegeConseilAdministration,
        verbose_name='Siège occupé',
        on_delete=models.PROTECT,
        related_name='occupations',
        null=True,
        blank=True,
    )
    remplace_mandat = models.ForeignKey(
        'self',
        verbose_name='Remplace',
        on_delete=models.PROTECT,
        related_name='remplacements',
        null=True,
        blank=True,
        help_text='Occupation interrompue dont le reliquat de mandat est repris.',
    )
    fonctions = models.ManyToManyField(FonctionConseilAdministration, verbose_name='Fonctions', blank=True, related_name='membres_conseil')
    date_debut = models.DateField('Date de début du mandat', null=True, blank=True)
    date_fin = models.DateField('Date de fin prévue du mandat', null=True, blank=True)
    date_fin_reelle = models.DateField('Date de fin réelle', null=True, blank=True)
    mode_entree = models.CharField("Mode d'entrée", max_length=30, choices=MODE_ENTREE_CHOICES, default='elu')
    mode_sortie = models.CharField('Mode de sortie', max_length=30, choices=MODE_SORTIE_CHOICES, blank=True)
    motif_sortie = models.TextField('Précisions sur la sortie', blank=True)
    statut_mandat = models.CharField('Statut du mandat', max_length=30, choices=STATUT_MANDAT_CHOICES, default='en_cours')
    tiers_sortant = models.CharField('Tiers sortant', max_length=20, choices=TIERS_CHOICES, blank=True)
    date_cooptation = models.DateField('Date de cooptation', null=True, blank=True)
    date_validation_ag = models.DateField('Date de validation AG', null=True, blank=True)
    statut_ratification = models.CharField(
        'Statut de ratification',
        max_length=20,
        choices=STATUT_RATIFICATION_CHOICES,
        default='non_concerne',
    )
    decision_ag = models.TextField('Décision / référence du procès-verbal', blank=True)
    a_valider_ag = models.BooleanField('À valider en AG', default=False)
    actif = models.BooleanField('Mandat actif', default=True)
    ordre_affichage = models.PositiveIntegerField("Ordre d'affichage", default=100)
    notes = models.TextField('Notes', blank=True)

    class Meta:
        verbose_name = "Occupation d'un mandat de gouvernance"
        verbose_name_plural = "Gouvernance — mandats et occupations"
        ordering = ['ordre_affichage', 'adherent__nom', 'adherent__prenom']
        indexes = [
            models.Index(fields=['saison', 'actif']),
            models.Index(fields=['statut_mandat', 'tiers_sortant']),
            models.Index(fields=['mode_entree', 'a_valider_ag']),
            models.Index(fields=['siege', 'actif']),
            models.Index(fields=['statut_ratification', 'actif']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['adherent', 'saison'], name='unique_membre_ca_adherent_saison'),
            models.CheckConstraint(
                condition=Q(date_fin__isnull=True) | Q(date_debut__isnull=True) | Q(date_fin__gte=models.F('date_debut')),
                name='mandat_date_fin_apres_debut',
            ),
            models.CheckConstraint(
                condition=Q(date_fin_reelle__isnull=True) | Q(date_debut__isnull=True) | Q(date_fin_reelle__gte=models.F('date_debut')),
                name='mandat_date_fin_reelle_apres_debut',
            ),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.saison}'

    @property
    def fonctions_lisibles(self):
        noms = list(self.fonctions.filter(active=True).order_by('ordre_affichage', 'nom').values_list('nom', flat=True))
        return ', '.join(noms) if noms else 'Membre'

    def clean(self):
        if self.adherent_id and self.saison_id and self.adherent.club_id != self.saison.club_id:
            raise ValidationError("La personne et la saison doivent appartenir à la même association.")
        if self.siege_id and self.saison_id and self.siege.club_id != self.saison.club_id:
            raise ValidationError("Le siège et la saison doivent appartenir à la même association.")
        if self.remplace_mandat_id:
            remplace = self.remplace_mandat
            if remplace.pk == self.pk:
                raise ValidationError("Une occupation ne peut pas se remplacer elle-même.")
            if self.saison_id and remplace.saison.club_id != self.saison.club_id:
                raise ValidationError("Le mandat remplacé appartient à une autre association.")
            if not self.siege_id and remplace.siege_id:
                self.siege = remplace.siege
            if remplace.date_fin:
                self.date_fin = remplace.date_fin
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError('La date de fin du mandat ne peut pas être antérieure à la date de début.')
        if self.date_debut and self.date_fin_reelle and self.date_fin_reelle < self.date_debut:
            raise ValidationError('La date de fin réelle ne peut pas être antérieure à la date de début.')

        config = None
        if self.saison_id:
            config = ConfigurationGouvernance.objects.filter(club=self.saison.club).first()
        if self.mode_entree == 'coopte':
            if config and not config.cooptation_autorisee:
                raise ValidationError('La cooptation est désactivée dans les paramètres de gouvernance.')
            if not self.date_cooptation:
                self.date_cooptation = self.date_debut
            ratification_requise = not config or config.ratification_cooptation_obligatoire
            if ratification_requise and self.statut_ratification == 'non_concerne':
                self.statut_ratification = 'provisoire'
            self.a_valider_ag = self.statut_ratification == 'provisoire'
        else:
            self.statut_ratification = 'non_concerne'
            self.a_valider_ag = False

        if self.statut_ratification == 'ratifiee':
            self.a_valider_ag = False
            if not self.date_validation_ag:
                raise ValidationError({'date_validation_ag': "La date de l'AG est obligatoire pour une ratification."})
        elif self.statut_ratification == 'refusee':
            self.a_valider_ag = False
            self.actif = False
            self.mode_sortie = 'non_ratification'
            self.date_fin_reelle = self.date_validation_ag or self.date_fin_reelle

        if self.date_fin_reelle:
            self.actif = False
            if self.statut_mandat in ('en_cours', 'a_valider_ag'):
                self.statut_mandat = 'termine'
        elif self.a_valider_ag:
            self.statut_mandat = 'a_valider_ag'

    def save(self, *args, **kwargs):
        if not self.date_debut and self.saison_id:
            self.date_debut = self.saison.date_debut
        self.full_clean()
        super().save(*args, **kwargs)


class EvenementClub(models.Model):
    TYPE_CHOICES = [
        ('sortie', 'Sortie club'),
        ('reunion', 'Réunion'),
        ('repas', 'Repas'),
        ('course_nature', 'Course nature'),
        ('autre', 'Autre événement'),
    ]
    club = models.ForeignKey(Club, verbose_name='Association', on_delete=models.CASCADE, related_name='evenements')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.SET_NULL, null=True, blank=True, related_name='evenements')
    titre = models.CharField('Titre', max_length=180)
    type_evenement = models.CharField("Type d'événement", max_length=40, choices=TYPE_CHOICES, default='sortie')
    description = models.TextField('Description', blank=True)
    date_debut = models.DateTimeField('Date et heure de début')
    date_fin = models.DateTimeField('Date et heure de fin', null=True, blank=True)
    lieu = models.CharField('Lieu', max_length=255, blank=True)
    date_limite_reponse = models.DateTimeField('Date limite de réponse', null=True, blank=True)
    accepte_accompagnants = models.BooleanField('Accompagnants autorisés', default=True)
    demande_taille_tshirt = models.BooleanField('Demander la taille de tee-shirt', default=False)
    actif = models.BooleanField('Événement actif', default=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)

    class Meta:
        verbose_name = 'Événement club'
        verbose_name_plural = 'Événements club'
        ordering = ['-date_debut', 'titre']
        indexes = [models.Index(fields=['club', 'saison', 'date_debut']), models.Index(fields=['type_evenement', 'actif'])]
        constraints = [
            models.CheckConstraint(
                condition=Q(date_fin__isnull=True) | Q(date_fin__gte=models.F('date_debut')),
                name='evenement_date_fin_apres_debut',
            ),
        ]

    def __str__(self):
        return self.titre

    def clean(self):
        if self.saison_id and self.club_id and self.saison.club_id != self.club_id:
            raise ValidationError("La saison sélectionnée n'appartient pas à cette association.")
        if self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError('La date de fin ne peut pas être antérieure à la date de début.')
        if self.date_limite_reponse and self.date_limite_reponse > self.date_debut:
            raise ValidationError("La date limite de réponse doit précéder le début de l'événement.")
        if self.saison_id and self.date_debut:
            date_locale = timezone.localtime(self.date_debut).date() if timezone.is_aware(self.date_debut) else self.date_debut.date()
            if not (self.saison.date_debut <= date_locale <= self.saison.date_fin):
                raise ValidationError("La date de l'événement doit être comprise dans la saison sportive.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ReponseEvenement(models.Model):
    REPONSE_CHOICES = [
        ('en_attente', 'En attente'),
        ('oui', 'Oui'),
        ('non', 'Non'),
        ('peut_etre', 'Peut-être'),
    ]
    TAILLE_CHOICES = [('', '—'), ('XS', 'XS'), ('S', 'S'), ('M', 'M'), ('L', 'L'), ('XL', 'XL'), ('XXL', 'XXL'), ('3XL', '3XL')]
    evenement = models.ForeignKey(EvenementClub, verbose_name='Événement', on_delete=models.CASCADE, related_name='reponses')
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.SET_NULL, null=True, blank=True, related_name='reponses_evenements')
    prenom_externe = models.CharField('Prénom externe', max_length=100, blank=True)
    nom_externe = models.CharField('Nom externe', max_length=100, blank=True)
    email = models.EmailField('Email de réponse', blank=True)
    telephone = models.CharField('Téléphone', max_length=30, blank=True)
    reponse = models.CharField('Réponse', max_length=20, choices=REPONSE_CHOICES, default='en_attente')
    taille_tshirt = models.CharField('Taille tee-shirt', max_length=10, choices=TAILLE_CHOICES, blank=True)
    commentaire = models.TextField('Commentaire', blank=True)
    token = models.CharField(
        'Jeton sécurisé',
        max_length=64,
        unique=True,
        default=generer_token_securise,
        editable=False,
    )
    date_reponse = models.DateTimeField('Date de réponse', null=True, blank=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)

    class Meta:
        verbose_name = "Réponse à un événement"
        verbose_name_plural = "Réponses aux événements"
        ordering = ['evenement', 'adherent__nom', 'nom_externe']
        indexes = [models.Index(fields=['evenement', 'reponse'])]
        constraints = [
            models.UniqueConstraint(fields=['evenement', 'adherent'], condition=Q(adherent__isnull=False), name='unique_reponse_evenement_adherent'),
        ]

    def __str__(self):
        return f'{self.personne_affichee} - {self.evenement} - {self.get_reponse_display()}'

    @property
    def personne_affichee(self):
        if self.adherent_id:
            return str(self.adherent)
        return f'{self.prenom_externe} {self.nom_externe}'.strip() or self.email or 'Contact externe'

    def clean(self):
        if self.adherent_id and self.evenement_id and self.adherent.club_id != self.evenement.club_id:
            raise ValidationError("L'adhérent et l'événement doivent appartenir à la même association.")
        if not self.adherent_id and not any([self.prenom_externe.strip(), self.nom_externe.strip(), self.email.strip()]):
            raise ValidationError("Une identité externe ou une adresse email est obligatoire.")
        if self.evenement_id:
            if not self.evenement.actif:
                raise ValidationError("Cet événement n'accepte plus de réponses.")
            if self.evenement.date_limite_reponse and timezone.now() > self.evenement.date_limite_reponse:
                raise ValidationError("La date limite de réponse est dépassée.")
            if not self.evenement.demande_taille_tshirt:
                self.taille_tshirt = ''
        self.prenom_externe = normaliser_prenom(self.prenom_externe)
        self.nom_externe = normaliser_nom(self.nom_externe)
        self.email = normaliser_email(self.email)
        self.telephone = normaliser_telephone(self.telephone)

    def save(self, *args, **kwargs):
        if self.reponse != 'en_attente' and not self.date_reponse:
            self.date_reponse = timezone.now()
        if self.adherent_id and not self.email:
            self.email = self.adherent.email
        self.full_clean()
        super().save(*args, **kwargs)


class AccompagnantEvenement(models.Model):
    reponse = models.ForeignKey(ReponseEvenement, verbose_name='Réponse', on_delete=models.CASCADE, related_name='accompagnants')
    prenom = models.CharField('Prénom', max_length=100)
    nom = models.CharField('Nom', max_length=100)
    lien = models.CharField('Lien avec le participant', max_length=100, blank=True, help_text='Exemple : conjoint, conjointe, enfant, ami.')
    repas = models.BooleanField('Participe au repas', default=True)
    commentaire = models.CharField('Commentaire', max_length=255, blank=True)

    class Meta:
        verbose_name = "Accompagnant d'événement"
        verbose_name_plural = "Accompagnants d'événements"
        ordering = ['nom', 'prenom']

    def __str__(self):
        return f'{self.prenom} {self.nom}'

    def clean(self):
        if self.reponse_id and not self.reponse.evenement.accepte_accompagnants:
            raise ValidationError("Cet événement n'accepte pas les accompagnants.")
        self.prenom = normaliser_prenom(self.prenom)
        self.nom = normaliser_nom(self.nom)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Manifestation(models.Model):
    """Événement opérationnel nécessitant services et bénévoles.

    Ce modèle généralise l'ancien concept de « course nature » afin de couvrir
    les manifestations sportives, culturelles, caritatives ou associatives.
    """

    TYPE_CHOICES = [
        ("course", "Course sportive"),
        ("trail", "Trail / course nature"),
        ("randonnee", "Randonnée"),
        ("marche", "Marche"),
        ("cyclo", "Événement cycliste"),
        ("triathlon", "Triathlon / multisport"),
        ("tournoi", "Tournoi"),
        ("festival", "Festival"),
        ("kermesse", "Kermesse"),
        ("collecte", "Collecte / action caritative"),
        ("forum", "Forum des associations"),
        ("salon", "Salon / exposition"),
        ("gala", "Gala / spectacle"),
        ("journee_portes_ouvertes", "Journée portes ouvertes"),
        ("organisation_interne", "Organisation interne"),
        ("autre", "Autre manifestation"),
    ]

    club = models.ForeignKey(
        Club,
        verbose_name="Association",
        on_delete=models.CASCADE,
        related_name="manifestations",
    )
    saison = models.ForeignKey(
        SaisonSportive,
        verbose_name="Saison sportive",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manifestations",
    )
    type_manifestation = models.CharField(
        "Type de manifestation",
        max_length=40,
        choices=TYPE_CHOICES,
        default="autre",
    )
    nom = models.CharField(
        "Nom de la manifestation",
        max_length=180,
    )
    date = models.DateField("Date de la manifestation")
    lieu = models.CharField("Lieu", max_length=255, blank=True)
    description = models.TextField("Description", blank=True)
    repas_benevoles_prevu = models.BooleanField(
        "Repas des bénévoles prévu",
        default=True,
    )
    demande_taille_tshirt = models.BooleanField(
        "Demander la taille de tee-shirt",
        default=False,
    )
    active = models.BooleanField(
        "Manifestation active",
        default=True,
    )

    class Meta:
        verbose_name = "Manifestation"
        verbose_name_plural = "Manifestations"
        ordering = ["-date", "nom"]
        indexes = [
            models.Index(fields=["club", "saison", "date"]),
            models.Index(fields=["club", "type_manifestation", "active"]),
        ]

    def __str__(self):
        return f"{self.nom} - {self.date}"

    def clean(self):
        self.nom = (self.nom or "").strip()

        if self.saison_id and self.club_id:
            if self.saison.club_id != self.club_id:
                raise ValidationError(
                    "La saison sélectionnée n'appartient pas à cette association."
                )

        if self.saison_id and self.date:
            if not (
                self.saison.date_debut
                <= self.date
                <= self.saison.date_fin
            ):
                raise ValidationError(
                    "La date de la manifestation doit être comprise "
                    "dans la saison sportive."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ServiceManifestation(models.Model):
    SERVICE_CHOICES = [
        ("accueil", "Accueil participants"),
        ("inscriptions", "Inscriptions / remise de documents"),
        ("securite", "Sécurité / signaleurs"),
        ("ravitaillement", "Ravitaillement"),
        ("restauration", "Restauration"),
        ("logistique", "Logistique"),
        ("communication", "Communication"),
        ("installation", "Installation / montage"),
        ("demontage", "Démontage / rangement"),
        ("animation", "Animation"),
        ("parcours", "Parcours / balisage"),
        ("photos", "Photos / médias"),
        ("transport", "Transport"),
        ("billetterie", "Billetterie"),
        ("autre", "Autre service"),
    ]

    manifestation = models.ForeignKey(
        Manifestation,
        verbose_name="Manifestation",
        on_delete=models.CASCADE,
        related_name="services",
    )
    type_service = models.CharField(
        "Service",
        max_length=40,
        choices=SERVICE_CHOICES,
        default="logistique",
    )
    nom = models.CharField(
        "Nom affiché",
        max_length=160,
        blank=True,
    )
    description = models.TextField("Description", blank=True)
    capacite_souhaitee = models.PositiveIntegerField(
        "Nombre souhaité de bénévoles",
        default=1,
        validators=[MinValueValidator(1)],
    )
    ordre_affichage = models.PositiveIntegerField(
        "Ordre d'affichage",
        default=100,
    )

    class Meta:
        verbose_name = "Service de manifestation"
        verbose_name_plural = "Services de manifestation"
        ordering = ["ordre_affichage", "type_service", "nom"]
        indexes = [
            models.Index(
                fields=["manifestation", "ordre_affichage", "type_service"]
            ),
        ]

    def __str__(self):
        return self.nom or self.get_type_service_display()

    def clean(self):
        self.nom = (self.nom or "").strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # Compatibilité transitoire avec l'ancien vocabulaire.
    @property
    def course(self):
        return self.manifestation

    @course.setter
    def course(self, value):
        self.manifestation = value


class BenevoleManifestation(models.Model):
    DISPONIBILITE_CHOICES = [
        ("en_attente", "En attente"),
        ("oui", "Oui"),
        ("non", "Non"),
        ("a_confirmer", "À confirmer"),
    ]
    SOURCE_CHOICES = [
        ("adherent", "Adhérent"),
        ("externe", "Externe à l'association"),
    ]
    TAILLE_CHOICES = ReponseEvenement.TAILLE_CHOICES

    manifestation = models.ForeignKey(
        Manifestation,
        verbose_name="Manifestation",
        on_delete=models.CASCADE,
        related_name="benevoles",
    )
    service = models.ForeignKey(
        ServiceManifestation,
        verbose_name="Service",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="benevoles",
    )
    adherent = models.ForeignKey(
        Adherent,
        verbose_name="Adhérent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="benevolats_manifestations",
    )
    source = models.CharField(
        "Origine",
        max_length=20,
        choices=SOURCE_CHOICES,
        default="adherent",
    )
    prenom = models.CharField("Prénom", max_length=100, blank=True)
    nom = models.CharField("Nom", max_length=100, blank=True)
    email = models.EmailField("Email", blank=True)
    telephone = models.CharField("Téléphone", max_length=30, blank=True)
    disponibilite = models.CharField(
        "Disponibilité",
        max_length=20,
        choices=DISPONIBILITE_CHOICES,
        default="en_attente",
    )
    participe_repas = models.BooleanField(
        "Participe au repas des bénévoles",
        default=True,
    )
    taille_tshirt = models.CharField(
        "Taille tee-shirt",
        max_length=10,
        choices=TAILLE_CHOICES,
        blank=True,
    )
    commentaire = models.TextField("Commentaire", blank=True)
    token = models.CharField(
        "Jeton sécurisé",
        max_length=64,
        unique=True,
        default=generer_token_securise,
        editable=False,
    )
    date_reponse = models.DateTimeField(
        "Date de réponse",
        null=True,
        blank=True,
    )
    date_creation = models.DateTimeField(
        "Date de création",
        auto_now_add=True,
    )

    class Meta:
        verbose_name = "Bénévole de manifestation"
        verbose_name_plural = "Bénévoles de manifestation"
        ordering = [
            "manifestation",
            "service__ordre_affichage",
            "nom",
            "prenom",
        ]
        indexes = [
            models.Index(
                fields=["manifestation", "disponibilite"]
            ),
            models.Index(
                fields=["source", "nom", "prenom"]
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["manifestation", "adherent"],
                condition=Q(adherent__isnull=False),
                name="unique_benevole_manifestation_adherent",
            ),
        ]

    def __str__(self):
        return self.personne_affichee

    @property
    def personne_affichee(self):
        if self.adherent_id:
            return str(self.adherent)

        return (
            f"{self.prenom} {self.nom}".strip()
            or self.email
            or "Bénévole externe"
        )

    def clean(self):
        if self.adherent_id and self.manifestation_id:
            if self.adherent.club_id != self.manifestation.club_id:
                raise ValidationError(
                    "L'adhérent et la manifestation doivent appartenir "
                    "à la même association."
                )

        if self.service_id and self.manifestation_id:
            if self.service.manifestation_id != self.manifestation_id:
                raise ValidationError(
                    "Le service sélectionné n'appartient pas "
                    "à cette manifestation."
                )

        if not self.adherent_id and not any(
            [
                self.prenom.strip(),
                self.nom.strip(),
                self.email.strip(),
            ]
        ):
            raise ValidationError(
                "Une identité externe ou une adresse email est obligatoire."
            )

        if self.manifestation_id:
            if not self.manifestation.active:
                raise ValidationError(
                    "Cette manifestation n'accepte plus de réponses."
                )

            if not self.manifestation.repas_benevoles_prevu:
                self.participe_repas = False

            if not self.manifestation.demande_taille_tshirt:
                self.taille_tshirt = ""

        self.prenom = normaliser_prenom(self.prenom)
        self.nom = normaliser_nom(self.nom)
        self.email = normaliser_email(self.email)
        self.telephone = normaliser_telephone(self.telephone)

    def save(self, *args, **kwargs):
        if self.adherent_id:
            self.source = "adherent"

            if not self.prenom:
                self.prenom = self.adherent.prenom
            if not self.nom:
                self.nom = self.adherent.nom
            if not self.email:
                self.email = self.adherent.email
            if not self.telephone:
                self.telephone = self.adherent.telephone
        else:
            self.source = "externe"

        if (
            self.disponibilite != "en_attente"
            and not self.date_reponse
        ):
            self.date_reponse = timezone.now()

        self.full_clean()
        super().save(*args, **kwargs)

    # Compatibilité transitoire avec l'ancien vocabulaire.
    @property
    def course(self):
        return self.manifestation

    @course.setter
    def course(self, value):
        self.manifestation = value


# ---------------------------------------------------------------------------
# Alias temporaires de compatibilité
# ---------------------------------------------------------------------------
#
# Ils permettent aux anciens imports de continuer à fonctionner pendant la
# migration progressive de forms.py, views.py, admin.py et des templates.
CourseNature = Manifestation
ServiceCourseNature = ServiceManifestation
BenevoleCourseNature = BenevoleManifestation
