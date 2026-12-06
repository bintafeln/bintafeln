from django.urls import path

from apps.kalender import views

app_name = "kalender"

urlpatterns = [
    path("", views.start, name="start"),
    path("termin/neu/", views.termin_neu, name="termin_neu"),
    path("termin/<int:pk>/", views.termin, name="termin"),
    path("termin/<int:pk>/loeschen/", views.termin_loeschen, name="termin_loeschen"),
    path("export.ics", views.export, name="export"),
    path("abo/<str:schluessel>.ics", views.abo, name="abo"),
    path("abo/neu/", views.abo_neu, name="abo_neu"),
    path("abo/ende/", views.abo_ende, name="abo_ende"),
    path("einrichten/", views.einrichten, name="einrichten"),
    path("einrichten/neu/", views.kalender_bearbeiten, name="kalender_neu"),
    path("einrichten/<int:pk>/", views.kalender_bearbeiten, name="kalender"),
    path("einrichten/<int:pk>/suchen/", views.suchen, name="suchen"),
    path("einrichten/<int:pk>/uebernehmen/", views.uebernehmen, name="uebernehmen"),
    path("einrichten/<int:pk>/abrufen/", views.abrufen, name="abrufen"),
    path("einrichten/<int:pk>/loeschen/", views.kalender_loeschen, name="kalender_loeschen"),
]
