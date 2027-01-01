from django.urls import path

from apps.einladungen import views

app_name = "einladungen"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("neu/", views.bearbeiten, name="neu"),
    path("suchen/", views.suchen, name="suchen"),
    path("gast/<int:pk>/", views.gast, name="gast"),
    path("<int:pk>/", views.einladung, name="einladung"),
    path("<int:pk>/text/", views.bearbeiten, name="bearbeiten"),
    path("<int:pk>/gaeste/", views.gaeste_waehlen, name="gaeste"),
    path("<int:pk>/gaeste/entfernen/", views.entfernen, name="entfernen"),
    path("<int:pk>/liste/", views.herunterladen, name="herunterladen"),
    path("<int:pk>/aktion/", views.aktion, name="aktion"),
    path("<int:pk>/stand/", views.stand, name="stand"),
    path("antwort/<str:marke>/", views.antwort, name="antwort"),
]
