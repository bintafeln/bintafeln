from django.urls import path

from apps.gebaeude import views, views_energie, views_temperatur, views_vorheizen

app_name = "gebaeude"

urlpatterns = [
    path("", views.start, name="start"),
    path("fenster/", views.fenster, name="fenster"),
    path("heizung/", views.heizung, name="heizung"),
    path("heizung/<int:pk>/verlauf/", views_temperatur.verlauf, name="heizung_verlauf"),
    path("vorheizen/", views_vorheizen.jetzt, name="vorheizen_jetzt"),
    path("vorheizen/planen/", views_vorheizen.liste, name="vorheizen"),
    path("vorheizen/<int:pk>/", views_vorheizen.bearbeiten, name="vorheizen_bearbeiten"),
    path("vorheizen/<int:pk>/loeschen/", views_vorheizen.loeschen, name="vorheizen_loeschen"),
    path("schalter/", views.schalter, name="schalter"),
    path("schranke/", views.schranke, name="schranke"),
    path("energie/", views_energie.energie_seite, name="energie"),
    path("batterien/", views.batterien, name="batterien"),
    path("batterien/warnung/", views.batterie_eule, name="batterie_eule"),
    path("batterien/warnung/gelesen/", views.batterie_gelesen, name="batterie_gelesen"),
    path("<str:seite>/anordnen/", views.anordnen, name="anordnen"),
    path("<str:seite>/anordnen/speichern/", views.anordnen_speichern, name="anordnen_speichern"),
    path("<str:seite>/anordnen/neu/", views.abschnitt_neu, name="abschnitt_neu"),
    path("abschnitt/<int:pk>/loeschen/", views.abschnitt_loeschen, name="abschnitt_loeschen"),
    path("tuerfreigabe/", views.tuerfreigabe, name="tuerfreigabe"),
    path("melden/", views.melden, name="melden"),
    path("einrichten/", views.einrichten, name="einrichten"),
    path("geraet/<int:pk>/entfernen/", views.geraet_entfernen, name="geraet_entfernen"),
    path("einrichten/home-assistant.yaml", views.vorlage, name="vorlage"),
    path("geraet/<int:pk>/schalten/", views.schalten, name="schalten"),
]
