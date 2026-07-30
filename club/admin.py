from django.contrib import admin
from .models import (
    Club, SaisonSportive, Activite, LieuSeance, Adherent, AdhesionSaison, InscriptionActivite, Seance, Presence,
    FonctionConseilAdministration, MembreConseilAdministration, EvenementClub, ReponseEvenement, AccompagnantEvenement,
    CourseNature, ServiceCourseNature, BenevoleCourseNature, ReponseSondageSeance,
)

admin.site.site_header = 'Administration Running Club Croisicais'
admin.site.site_title = 'Running Club Croisicais'
admin.site.index_title = "Gestion de l'association"

@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ('nom','ville','email','telephone','actif')
    search_fields = ('nom','sigle','ville','email')
    list_filter = ('actif','ville','pays')

@admin.register(SaisonSportive)
class SaisonSportiveAdmin(admin.ModelAdmin):
    list_display = ('nom','club','date_debut','date_fin','active','cloturee')
    list_filter = ('club','active','cloturee')
    search_fields = ('nom','club__nom')

@admin.register(Activite)
class ActiviteAdmin(admin.ModelAdmin):
    list_display = ('nom','active')
    search_fields = ('nom',)
    list_filter = ('active',)

class AdhesionSaisonInline(admin.TabularInline):
    model = AdhesionSaison
    extra = 0
    autocomplete_fields = ('saison',)


class InscriptionActiviteInline(admin.TabularInline):
    model = InscriptionActivite
    extra = 0
    autocomplete_fields = ('activite','saison')


@admin.register(LieuSeance)
class LieuSeanceAdmin(admin.ModelAdmin):
    list_display = ('nom', 'type_lieu', 'commune', 'actif')
    search_fields = ('nom', 'commune', 'adresse', 'precisions')
    list_filter = ('type_lieu', 'actif', 'commune')

@admin.register(Adherent)
class AdherentAdmin(admin.ModelAdmin):
    list_display = ('nom','prenom','club','email','telephone','statut')
    search_fields = ('nom','prenom','email','telephone')
    list_filter = ('club','statut')
    inlines = [AdhesionSaisonInline, InscriptionActiviteInline]


@admin.register(AdhesionSaison)
class AdhesionSaisonAdmin(admin.ModelAdmin):
    list_display = ('adherent', 'saison', 'date_adhesion', 'date_fin', 'statut')
    search_fields = ('adherent__nom', 'adherent__prenom', 'adherent__email', 'saison__nom')
    list_filter = ('saison', 'statut')
    autocomplete_fields = ('adherent', 'saison')

@admin.register(InscriptionActivite)
class InscriptionActiviteAdmin(admin.ModelAdmin):
    list_display = ('adherent','activite','saison','date_debut','date_fin','active')
    search_fields = ('adherent__nom','adherent__prenom','activite__nom','saison__nom')
    list_filter = ('activite','saison','active')
    autocomplete_fields = ('adherent','activite','saison')

class PresenceInline(admin.TabularInline):
    model = Presence
    extra = 0
    autocomplete_fields = ('adherent',)

@admin.register(Seance)
class SeanceAdmin(admin.ModelAdmin):
    list_display = ('date','heure_debut','activite','saison','club','lieu_rendez_vous','lieu_seance','pique_nique_possible','annulee','cloturee')
    search_fields = ('lieu','lieu_rendez_vous','lieu_seance','lieu_rendez_vous_obj__nom','lieu_seance_obj__nom','precisions_lieu','activite__nom','saison__nom')
    list_filter = ('club','saison','activite','annulee','cloturee')
    filter_horizontal = ('coachs',)
    autocomplete_fields = ('lieu_rendez_vous_obj', 'lieu_seance_obj')
    inlines = [PresenceInline]

@admin.register(Presence)
class PresenceAdmin(admin.ModelAdmin):
    list_display = ('seance','adherent','statut','date_pointage')
    search_fields = ('adherent__nom','adherent__prenom','seance__activite__nom')
    list_filter = ('statut','seance__saison','seance__activite')
    autocomplete_fields = ('seance','adherent')


@admin.register(FonctionConseilAdministration)
class FonctionConseilAdministrationAdmin(admin.ModelAdmin):
    list_display = ('nom','active','ordre_affichage')
    search_fields = ('nom','description')
    list_filter = ('active',)


@admin.register(MembreConseilAdministration)
class MembreConseilAdministrationAdmin(admin.ModelAdmin):
    list_display = ('adherent','saison','statut_mandat','mode_entree','tiers_sortant','a_valider_ag','actif','ordre_affichage','fonctions_admin')
    list_filter = ('saison','actif','statut_mandat','mode_entree','tiers_sortant','a_valider_ag','fonctions')
    search_fields = ('adherent__nom','adherent__prenom','adherent__email','fonctions__nom')
    autocomplete_fields = ('adherent','saison')
    filter_horizontal = ('fonctions',)

    def fonctions_admin(self, obj):
        return obj.fonctions_lisibles
    fonctions_admin.short_description = 'Fonctions'


class AccompagnantEvenementInline(admin.TabularInline):
    model = AccompagnantEvenement
    extra = 0


@admin.register(EvenementClub)
class EvenementClubAdmin(admin.ModelAdmin):
    list_display = ('titre','type_evenement','club','saison','date_debut','actif')
    list_filter = ('club','saison','type_evenement','actif')
    search_fields = ('titre','description','lieu')
    autocomplete_fields = ('club','saison')


@admin.register(ReponseEvenement)
class ReponseEvenementAdmin(admin.ModelAdmin):
    list_display = ('evenement','personne_affichee','reponse','date_reponse')
    list_filter = ('evenement','reponse')
    search_fields = ('adherent__nom','adherent__prenom','prenom_externe','nom_externe','email')
    autocomplete_fields = ('evenement','adherent')
    readonly_fields = ('token','date_creation','date_reponse')
    inlines = [AccompagnantEvenementInline]


@admin.register(CourseNature)
class CourseNatureAdmin(admin.ModelAdmin):
    list_display = ('nom','date','club','saison','active')
    list_filter = ('club','saison','active')
    search_fields = ('nom','lieu')
    autocomplete_fields = ('club','saison')


@admin.register(ServiceCourseNature)
class ServiceCourseNatureAdmin(admin.ModelAdmin):
    list_display = ('course','type_service','nom','capacite_souhaitee','ordre_affichage')
    list_filter = ('course','type_service')
    search_fields = ('nom','description')
    autocomplete_fields = ('course',)


@admin.register(BenevoleCourseNature)
class BenevoleCourseNatureAdmin(admin.ModelAdmin):
    list_display = ('course','personne_affichee','service','disponibilite','participe_repas','taille_tshirt')
    list_filter = ('course','service','disponibilite','source','participe_repas','taille_tshirt')
    search_fields = ('adherent__nom','adherent__prenom','prenom','nom','email','telephone')
    autocomplete_fields = ('course','service','adherent')
    readonly_fields = ('token','date_creation','date_reponse')


@admin.register(ReponseSondageSeance)
class ReponseSondageSeanceAdmin(admin.ModelAdmin):
    list_display = ('seance', 'adherent', 'reponse', 'covoiturage', 'participe_pique_nique', 'date_reponse')
    list_filter = ('seance__saison', 'seance__activite', 'reponse', 'covoiturage', 'participe_pique_nique')
    search_fields = ('adherent__nom', 'adherent__prenom', 'adherent__email', 'seance__activite__nom')
    autocomplete_fields = ('seance', 'adherent')
    readonly_fields = ('token', 'date_creation', 'date_modification', 'date_reponse')
