from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from club import views as club_views

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='club:tableau_bord', permanent=False)),
    path('admin/', admin.site.urls),
    path('club/', include('club.urls')),
    path('r/seance/<str:token>/', club_views.repondre_sondage_seance, name='repondre_sondage_seance_public'),
]
