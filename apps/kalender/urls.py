from django.urls import path

from apps.kalender import views

app_name = "kalender"

urlpatterns = [
    path("", views.start, name="start"),
    path("termin/neu/", views.termin_neu, name="termin_neu"),
    path("termin/<int:pk>/", views.termin, name="termin"),
    path("termin/<int:pk>/loeschen/", views.termin_loeschen, name="termin_loeschen"),
    path("termin/<int:pk>/verschieben/", views.termin_verschieben, name="termin_verschieben"),
    path("farbe/", views.farbe, name="farbe"),
    path("einsaetze/", views.einsaetze, name="einsaetze"),
    path("export.ics", views.export, name="export"),
    path("abo/<str:schluessel>.ics", views.abo, name="abo"),
    path("abo/neu/", views.abo_neu, name="abo_neu"),
    path("abo/ende/", views.abo_ende, name="abo_ende"),
    path("erinnerungen/", views.erinnerungen, name="erinnerungen"),
    path("erinnerungen/gelesen/", views.erinnerungen_gelesen, name="erinnerungen_gelesen"),
    path("erinnerungen/wunsch/", views.erinnerungen_wunsch, name="erinnerungen_wunsch"),
    path("einrichten/", views.einrichten, name="einrichten"),
    path("einrichten/neu/", views.kalender_bearbeiten, name="kalender_neu"),
    path("einrichten/<int:pk>/", views.kalender_bearbeiten, name="kalender"),
    path("einrichten/<int:pk>/zeigen/", views.kalender_zeigen, name="kalender_zeigen"),
    path("zugang/neu/", views.zugang, name="zugang_neu"),
    path("zugang/<int:pk>/", views.zugang, name="zugang"),
    path("zugang/<int:pk>/suchen/", views.zugang_suchen, name="zugang_suchen"),
    path("zugang/<int:pk>/alle/", views.zugang_alle, name="zugang_alle"),
    path("zugang/<int:pk>/loeschen/", views.zugang_loeschen, name="zugang_loeschen"),
    path("einrichten/<int:pk>/abrufen/", views.abrufen, name="abrufen"),
    path("einrichten/<int:pk>/loeschen/", views.kalender_loeschen, name="kalender_loeschen"),
]
