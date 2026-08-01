"""
Configuration principale des URL du projet GestionR2C.
"""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from club import views as club_views


# Personnalisation de l'interface d'administration Django.
admin.site.site_header = "GestionR2C"
admin.site.site_title = "GestionR2C"
admin.site.index_title = "Administration"


urlpatterns = [
    path(
        "",
        RedirectView.as_view(
            pattern_name="club:tableau_bord",
            permanent=False,
        ),
        name="accueil",
    ),
    path(
        "admin/",
        admin.site.urls,
    ),
    
    path(
        "setup/",
         include("bootstrap.urls")),
    
    path(
        "club/",
        include(("club.urls", "club"), namespace="club"),
    ),
    path(
        "r/seance/<str:token>/",
        club_views.repondre_sondage_seance,
        name="repondre_sondage_seance_public",
    ),
]


# Gestionnaires d'erreur personnalisés.
#
# Activez ces lignes uniquement après avoir créé les fonctions correspondantes
# dans club/views.py avec les signatures Django attendues :
#
# def erreur_400(request, exception):
# def erreur_403(request, exception):
# def erreur_404(request, exception):
# def erreur_500(request):
#
# handler400 = "club.views.erreur_400"
# handler403 = "club.views.erreur_403"
# handler404 = "club.views.erreur_404"
# handler500 = "club.views.erreur_500"