from django.urls import path

from . import views


app_name = "bootstrap"


urlpatterns = [
    path(
        "",
        views.bienvenue,
        name="bienvenue",
    ),
    path(
        "organisation/",
        views.organisation,
        name="organisation",
    ),
    path(
        "club/",
        views.club,
        name="club",
    ),
    path(
        "confirmation/",
        views.confirmation,
        name="confirmation",
    ),
    path(
        "termine/",
        views.termine,
        name="termine",
    ),
]