from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
import re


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
    seuil_assiduite_faible = models.PositiveIntegerField("Seuil d'assiduité faible en %", default=50)
    seuil_assiduite_alerte = models.PositiveIntegerField("Seuil d'assiduité critique en %", default=30)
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
        ]

    def __str__(self):
        return self.nom

    def clean(self):
        if self.date_debut and self.date_fin and self.date_fin <= self.date_debut:
            raise ValidationError('La date de fin de saison doit être postérieure à la date de début.')
        if self.active and self.cloturee:
            raise ValidationError('Une saison clôturée ne peut pas être active.')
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
    nom = models.CharField("Nom de l'activité", max_length=100, unique=True)
    description = models.TextField('Description', blank=True)
    active = models.BooleanField('Activité active', default=True)

    class Meta:
        verbose_name = 'Activité'
        verbose_name_plural = 'Activités'
        ordering = ['nom']

    def __str__(self):
        return self.nom


class LieuSeance(models.Model):
    TYPE_CHOICES = [
        ('rendez_vous', 'Lieu de rendez-vous / point de rassemblement'),
        ('seance', 'Lieu réel de séance / spot / parcours'),
        ('mixte', 'Rendez-vous et séance au même endroit'),
    ]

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
        constraints = [
            models.UniqueConstraint(fields=['nom', 'commune', 'type_lieu'], name='unique_lieu_seance_nom_commune_type')
        ]

    def __str__(self):
        suffixe = f' — {self.commune}' if self.commune else ''
        return f'{self.nom}{suffixe}'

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
    date_inscription = models.DateField("Date d'inscription", null=True, blank=True)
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
    """Adhésion ou réadhésion d'une personne au club pour une saison sportive.

    L'adhérent garde son identité permanente. Ce modèle porte la réalité
    annuelle : date d'adhésion/réadhésion, statut et historique saisonnier.
    Les inscriptions aux activités prennent cette date comme date de début
    par défaut.
    """

    STATUT_CHOICES = [
        ('actif', 'Actif / renouvelé'),
        ('non_renouvele', 'Non renouvelé'),
        ('suspendu', 'Suspendu'),
        ('invite', 'Invité'),
        ('ancien', 'Ancien adhérent'),
    ]

    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.CASCADE, related_name='adhesions_saison')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.CASCADE, related_name='adhesions')
    date_adhesion = models.DateField("Date d'adhésion / réadhésion")
    date_fin = models.DateField("Date de fin d'adhésion", null=True, blank=True)
    statut = models.CharField('Statut adhésion', max_length=30, choices=STATUT_CHOICES, default='actif')
    commentaire = models.TextField('Commentaire', blank=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)
    date_modification = models.DateTimeField('Dernière modification', auto_now=True)

    class Meta:
        verbose_name = 'Adhésion saisonnière'
        verbose_name_plural = 'Adhésions saisonnières'
        ordering = ['-saison__date_debut', 'adherent__nom', 'adherent__prenom']
        indexes = [
            models.Index(fields=['saison', 'statut']),
            models.Index(fields=['adherent', 'saison']),
            models.Index(fields=['date_adhesion']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['adherent', 'saison'], name='unique_adhesion_adherent_saison'),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.saison} - {self.date_adhesion}'

    @property
    def date_fin_effective(self):
        return self.date_fin or self.saison.date_fin

    @property
    def est_active(self):
        return self.statut in ('actif', 'invite')

    def clean(self):
        if self.adherent_id and self.saison_id and self.adherent.club_id != self.saison.club_id:
            raise ValidationError("L'adhérent et la saison doivent appartenir à la même association.")
        if self.saison_id and not self.date_adhesion:
            self.date_adhesion = self.saison.date_debut
        if self.date_adhesion and self.saison_id:
            if self.date_adhesion < self.saison.date_debut or self.date_adhesion > self.saison.date_fin:
                raise ValidationError("La date d'adhésion doit être comprise dans la saison sportive.")
        if self.date_fin:
            if self.date_adhesion and self.date_fin < self.date_adhesion:
                raise ValidationError("La date de fin d'adhésion ne peut pas être antérieure à la date d'adhésion.")
            if self.saison_id and self.date_fin > self.saison.date_fin:
                raise ValidationError("La date de fin d'adhésion ne peut pas dépasser la fin de saison.")

    def save(self, *args, **kwargs):
        if not self.date_adhesion and self.saison_id:
            self.date_adhesion = self.saison.date_debut
        self.full_clean()
        super().save(*args, **kwargs)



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
        constraints = [models.UniqueConstraint(fields=['adherent', 'activite', 'saison'], name='unique_inscription_adherent_activite_saison')]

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
        constraints = [models.UniqueConstraint(fields=['club', 'saison', 'activite', 'date', 'heure_debut'], name='unique_seance_par_creneau')]

    def __str__(self):
        return f'{self.activite} - {self.date}'

    def clean(self):
        if self.saison_id and self.saison.cloturee:
            raise ValidationError('Impossible de créer ou modifier une séance sur une saison clôturée.')
        if self.date and self.saison_id and not (self.saison.date_debut <= self.date <= self.saison.date_fin):
            raise ValidationError('La date de séance doit être comprise dans la saison sportive.')
        if self.club_id and self.saison_id and self.saison.club_id != self.club_id:
            raise ValidationError("La saison sélectionnée n'appartient pas à cette association.")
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
        if self.annulee and not self.date_annulation:
            self.date_annulation = timezone.now()
        if self.cloturee and not self.date_cloture:
            self.date_cloture = timezone.now()
        self.full_clean()
        super().save(*args, **kwargs)
        if self.annulee:
            self.presences.all().delete()

    def adherents_a_pointer(self):
        return Adherent.objects.filter(
            club=self.club,
            statut__in=['actif', 'invite'],
            inscriptions_activites__activite=self.activite,
            inscriptions_activites__saison=self.saison,
            inscriptions_activites__active=True,
            inscriptions_activites__date_debut__lte=self.date,
        ).filter(Q(inscriptions_activites__date_fin__isnull=True) | Q(inscriptions_activites__date_fin__gte=self.date)).distinct().order_by('nom', 'prenom')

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
        nom = (self.activite.nom or '').lower() if self.activite_id else ''
        if 'marche' in nom and 'nord' in nom:
            return (
                "Marche nordique : en principe lundi, mercredi et samedi à 9h30. "
                "Rendez-vous habituel au château d'eau au Croisic. "
                "Le lundi et le mercredi restent généralement au Croisic ; le samedi peut être à l'extérieur."
            )
        if 'nordic' in nom and 'tonic' in nom:
            return (
                "Nordic Tonic : en principe vendredi à 10h00. "
                "Le lieu de rendez-vous peut être différent du spot de séance."
            )
        if 'course' in nom:
            return (
                "Course à pied : en principe à 9h30, rendez-vous au château d'eau. "
                "Parcours variable, avec possibilité de sortie à l'extérieur."
            )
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
    seance = models.ForeignKey(Seance, verbose_name='Séance', on_delete=models.CASCADE, related_name='presences')
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.CASCADE, related_name='presences')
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
    token = models.CharField('Jeton sécurisé', max_length=64, unique=True, blank=True)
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
            models.Index(fields=['token']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['seance', 'adherent'], name='unique_reponse_sondage_seance_adherent'),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.seance} - {self.get_reponse_display()}'

    def clean(self):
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
        if not self.token:
            import secrets
            self.token = secrets.token_urlsafe(32)
        if self.reponse != 'en_attente' and not self.date_reponse:
            self.date_reponse = timezone.now()
        if self.reponse == 'en_attente':
            self.date_reponse = None
        if self.seance_id and not self.seance.pique_nique_possible:
            self.participe_pique_nique = False
        self.full_clean()
        super().save(*args, **kwargs)
        self.synchroniser_presence_previsionnelle()

    def synchroniser_presence_previsionnelle(self):
        if not self.seance_id or not self.adherent_id or self.seance.annulee or self.seance.cloturee:
            return
        if self.reponse not in ('oui', 'non'):
            return
        statut = 'present' if self.reponse == 'oui' else 'excuse'
        commentaire = 'Prérempli depuis réponse sondage : Oui' if self.reponse == 'oui' else 'Prérempli depuis réponse sondage : Non'
        Presence.objects.update_or_create(
            seance=self.seance,
            adherent=self.adherent,
            defaults={'statut': statut, 'commentaire': commentaire},
        )


class FonctionConseilAdministration(models.Model):
    nom = models.CharField('Nom de la fonction', max_length=80, unique=True)
    description = models.TextField('Description', blank=True)
    ordre_affichage = models.PositiveIntegerField("Ordre d'affichage", default=100)
    active = models.BooleanField('Fonction active', default=True)

    class Meta:
        verbose_name = "Fonction du conseil d'administration"
        verbose_name_plural = "Fonctions du conseil d'administration"
        ordering = ['ordre_affichage', 'nom']

    def __str__(self):
        return self.nom

    def clean(self):
        self.nom = (self.nom or '').strip()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class MembreConseilAdministration(models.Model):
    MODE_ENTREE_CHOICES = [
        ('elu', 'Élu'),
        ('reelu', 'Réélu'),
        ('coopte', 'Coopté'),
        ('nomme', 'Nommé'),
        ('invite_permanent', 'Invité permanent'),
    ]
    STATUT_MANDAT_CHOICES = [
        ('en_cours', 'En cours'),
        ('sortant', 'Sortant'),
        ('renouvele', 'Renouvelé'),
        ('a_valider_ag', 'À valider en AG'),
        ('termine', 'Terminé'),
    ]
    TIERS_CHOICES = [
        ('', '—'),
        ('tiers_1', 'Tiers 1'),
        ('tiers_2', 'Tiers 2'),
        ('tiers_3', 'Tiers 3'),
    ]
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.PROTECT, related_name='mandats_conseil')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.PROTECT, related_name='membres_conseil')
    fonctions = models.ManyToManyField(FonctionConseilAdministration, verbose_name='Fonctions', blank=True, related_name='membres_conseil')
    date_debut = models.DateField('Date de début du mandat', null=True, blank=True)
    date_fin = models.DateField('Date de fin prévue du mandat', null=True, blank=True)
    date_fin_reelle = models.DateField('Date de fin réelle', null=True, blank=True)
    mode_entree = models.CharField("Mode d'entrée", max_length=30, choices=MODE_ENTREE_CHOICES, default='elu')
    statut_mandat = models.CharField('Statut du mandat', max_length=30, choices=STATUT_MANDAT_CHOICES, default='en_cours')
    tiers_sortant = models.CharField('Tiers sortant', max_length=20, choices=TIERS_CHOICES, blank=True)
    date_cooptation = models.DateField('Date de cooptation', null=True, blank=True)
    date_validation_ag = models.DateField('Date de validation AG', null=True, blank=True)
    a_valider_ag = models.BooleanField('À valider en AG', default=False)
    actif = models.BooleanField('Mandat actif', default=True)
    ordre_affichage = models.PositiveIntegerField("Ordre d'affichage", default=100)
    notes = models.TextField('Notes', blank=True)

    class Meta:
        verbose_name = "Membre du conseil d'administration"
        verbose_name_plural = "Conseil d'administration"
        ordering = ['ordre_affichage', 'adherent__nom', 'adherent__prenom']
        indexes = [models.Index(fields=['saison', 'actif']), models.Index(fields=['statut_mandat', 'tiers_sortant']), models.Index(fields=['mode_entree', 'a_valider_ag'])]
        constraints = [
            models.UniqueConstraint(fields=['adherent', 'saison'], name='unique_membre_ca_adherent_saison'),
        ]

    def __str__(self):
        return f'{self.adherent} - {self.saison}'

    @property
    def fonctions_lisibles(self):
        noms = list(self.fonctions.filter(active=True).order_by('ordre_affichage', 'nom').values_list('nom', flat=True))
        return ', '.join(noms) if noms else 'Membre'

    def clean(self):
        if self.adherent_id and self.saison_id and self.adherent.club_id != self.saison.club_id:
            raise ValidationError("L'adhérent et la saison doivent appartenir à la même association.")
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError('La date de fin du mandat ne peut pas être antérieure à la date de début.')
        if self.date_debut and self.date_fin_reelle and self.date_fin_reelle < self.date_debut:
            raise ValidationError('La date de fin réelle ne peut pas être antérieure à la date de début.')
        if self.mode_entree == 'coopte' and self.a_valider_ag and not self.date_cooptation:
            self.date_cooptation = self.date_debut
        if self.date_fin_reelle:
            self.actif = False
            if self.statut_mandat == 'en_cours':
                self.statut_mandat = 'termine'
        if self.a_valider_ag and self.statut_mandat == 'en_cours':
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

    def __str__(self):
        return self.titre

    def clean(self):
        if self.saison_id and self.club_id and self.saison.club_id != self.club_id:
            raise ValidationError("La saison sélectionnée n'appartient pas à cette association.")
        if self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError('La date de fin ne peut pas être antérieure à la date de début.')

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
    token = models.CharField('Jeton sécurisé', max_length=64, unique=True, blank=True)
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

    def save(self, *args, **kwargs):
        if not self.token:
            import secrets
            self.token = secrets.token_urlsafe(32)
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


class CourseNature(models.Model):
    club = models.ForeignKey(Club, verbose_name='Association', on_delete=models.CASCADE, related_name='courses_nature')
    saison = models.ForeignKey(SaisonSportive, verbose_name='Saison sportive', on_delete=models.SET_NULL, null=True, blank=True, related_name='courses_nature')
    nom = models.CharField('Nom de la course', max_length=180, default='Course nature')
    date = models.DateField('Date de la course')
    lieu = models.CharField('Lieu', max_length=255, blank=True)
    description = models.TextField('Description', blank=True)
    repas_benevoles_prevu = models.BooleanField('Repas bénévoles prévu', default=True)
    demande_taille_tshirt = models.BooleanField('Demander la taille de tee-shirt', default=True)
    active = models.BooleanField('Course active', default=True)

    class Meta:
        verbose_name = 'Course nature'
        verbose_name_plural = 'Courses nature'
        ordering = ['-date', 'nom']
        indexes = [models.Index(fields=['club', 'saison', 'date'])]

    def __str__(self):
        return f'{self.nom} - {self.date}'

    def clean(self):
        if self.saison_id and self.club_id and self.saison.club_id != self.club_id:
            raise ValidationError("La saison sélectionnée n'appartient pas à cette association.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ServiceCourseNature(models.Model):
    SERVICE_CHOICES = [
        ('remise_dossards', 'Remise des dossards'),
        ('securite', 'Sécurité / signaleurs'),
        ('ravitaillement', 'Ravitaillement'),
        ('restauration', 'Restauration'),
        ('logistique', 'Logistique'),
        ('communication', 'Communication'),
        ('accueil', 'Accueil participants'),
        ('parcours', 'Balisage / parcours'),
        ('photos', 'Photos / médias'),
        ('autre', 'Autre service'),
    ]
    course = models.ForeignKey(CourseNature, verbose_name='Course nature', on_delete=models.CASCADE, related_name='services')
    type_service = models.CharField('Service', max_length=40, choices=SERVICE_CHOICES, default='logistique')
    nom = models.CharField('Nom affiché', max_length=160, blank=True)
    description = models.TextField('Description', blank=True)
    capacite_souhaitee = models.PositiveIntegerField('Nombre souhaité de bénévoles', default=1)
    ordre_affichage = models.PositiveIntegerField("Ordre d'affichage", default=100)

    class Meta:
        verbose_name = 'Service course nature'
        verbose_name_plural = 'Services course nature'
        ordering = ['ordre_affichage', 'type_service', 'nom']

    def __str__(self):
        return self.nom or self.get_type_service_display()


class BenevoleCourseNature(models.Model):
    DISPONIBILITE_CHOICES = [('en_attente', 'En attente'), ('oui', 'Oui'), ('non', 'Non'), ('a_confirmer', 'À confirmer')]
    SOURCE_CHOICES = [('adherent', 'Adhérent'), ('externe', 'Externe au club')]
    TAILLE_CHOICES = ReponseEvenement.TAILLE_CHOICES
    course = models.ForeignKey(CourseNature, verbose_name='Course nature', on_delete=models.CASCADE, related_name='benevoles')
    service = models.ForeignKey(ServiceCourseNature, verbose_name='Service', on_delete=models.SET_NULL, null=True, blank=True, related_name='benevoles')
    adherent = models.ForeignKey(Adherent, verbose_name='Adhérent', on_delete=models.SET_NULL, null=True, blank=True, related_name='benevolats_course_nature')
    source = models.CharField('Origine', max_length=20, choices=SOURCE_CHOICES, default='adherent')
    prenom = models.CharField('Prénom', max_length=100, blank=True)
    nom = models.CharField('Nom', max_length=100, blank=True)
    email = models.EmailField('Email', blank=True)
    telephone = models.CharField('Téléphone', max_length=30, blank=True)
    disponibilite = models.CharField('Disponibilité', max_length=20, choices=DISPONIBILITE_CHOICES, default='en_attente')
    participe_repas = models.BooleanField('Participe au repas bénévoles', default=True)
    taille_tshirt = models.CharField('Taille tee-shirt', max_length=10, choices=TAILLE_CHOICES, blank=True)
    commentaire = models.TextField('Commentaire', blank=True)
    token = models.CharField('Jeton sécurisé', max_length=64, unique=True, blank=True)
    date_reponse = models.DateTimeField('Date de réponse', null=True, blank=True)
    date_creation = models.DateTimeField('Date de création', auto_now_add=True)

    class Meta:
        verbose_name = 'Bénévole course nature'
        verbose_name_plural = 'Bénévoles course nature'
        ordering = ['course', 'service__ordre_affichage', 'nom', 'prenom']
        indexes = [models.Index(fields=['course', 'disponibilite']), models.Index(fields=['source', 'nom', 'prenom'])]
        constraints = [
            models.UniqueConstraint(fields=['course', 'adherent'], condition=Q(adherent__isnull=False), name='unique_benevole_course_adherent'),
        ]

    def __str__(self):
        return self.personne_affichee

    @property
    def personne_affichee(self):
        if self.adherent_id:
            return str(self.adherent)
        return f'{self.prenom} {self.nom}'.strip() or self.email or 'Bénévole externe'

    def save(self, *args, **kwargs):
        if not self.token:
            import secrets
            self.token = secrets.token_urlsafe(32)
        if self.adherent_id:
            self.source = 'adherent'
            if not self.prenom:
                self.prenom = self.adherent.prenom
            if not self.nom:
                self.nom = self.adherent.nom
            if not self.email:
                self.email = self.adherent.email
            if not self.telephone:
                self.telephone = self.adherent.telephone
        else:
            self.source = 'externe'
        if self.disponibilite != 'en_attente' and not self.date_reponse:
            self.date_reponse = timezone.now()
        self.full_clean()
        super().save(*args, **kwargs)
