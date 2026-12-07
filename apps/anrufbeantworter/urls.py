from django.urls import path

from apps.anrufbeantworter import views

app_name = "anrufbeantworter"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("<int:pk>/aufnahme/", views.aufnahme, name="aufnahme"),
    path("<int:pk>/gehoert/", views.gehoert, name="gehoert"),
    path("<int:pk>/loeschen/", views.loeschen, name="loeschen"),
    path("einrichten/", views.einrichten, name="einrichten"),
    path("einrichten/home-assistant.yaml", views.vorlage_yaml, name="vorlage_yaml"),
    path("einrichten/bintafeln_anrufbeantworter.ini", views.vorlage_ini, name="vorlage_ini"),
    path("einrichten/bintafeln_anrufbeantworter.py", views.programm, name="programm"),
    path("melden/", views.melden, name="melden"),
    path("aufnahme/", views.aufnahme_hochladen, name="aufnahme_hochladen"),
]
