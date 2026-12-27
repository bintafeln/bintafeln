from django.urls import path

from apps.mitglieder import views

app_name = "mitglieder"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("spalten/", views.spalten, name="spalten"),
    path("neu/", views.bearbeiten, name="neu"),
    path("einstellungen/", views.einstellungen, name="einstellungen"),
    path("versammlung/", views.versammlung, name="versammlung"),
    path("versammlung/teilnehmerliste/", views.versammlung_liste, name="versammlung_liste"),
    path("versammlung/zeigen/", views.versammlung_zeigen, name="versammlung_zeigen"),
    path("versammlung/schritt/", views.versammlung_schritt, name="versammlung_schritt"),
    path("versammlung/punkt/neu/", views.punkt_neu, name="punkt_neu"),
    path(
        "versammlung/tagesordnung/uebernehmen/",
        views.tagesordnung_uebernehmen,
        name="tagesordnung_uebernehmen",
    ),  # fmt: skip
    path("versammlung/punkt/<int:pk>/", views.punkt, name="punkt"),
    path("versammlung/punkt/<int:pk>/loeschen/", views.punkt_loeschen, name="punkt_loeschen"),
    path("versammlung/punkt/<int:pk>/hochladen/", views.inhalt_hochladen, name="inhalt_hochladen"),
    path("versammlung/punkt/<int:pk>/inhalt/", views.inhalt_neu, name="inhalt_neu"),
    path("versammlung/inhalt/<int:pk>/loeschen/", views.inhalt_loeschen, name="inhalt_loeschen"),
    path("versammlung/inhalt/<int:pk>/datei/", views.inhalt_datei, name="inhalt_datei"),
    path("versammlung/zeigen/inhalt/", views.versammlung_inhalt, name="versammlung_inhalt"),
    path("versammlung/gezeigt/<str:marke>/", views.gezeigt_datei, name="gezeigt_datei"),
    path(
        "versammlung/gezeigt/<str:marke>/seite/<int:nr>/", views.gezeigt_seite, name="gezeigt_seite"
    ),  # fmt: skip
    path("<int:pk>/", views.mitglied, name="mitglied"),
    path("<int:pk>/bearbeiten/", views.bearbeiten, name="bearbeiten"),
    path("<int:pk>/loeschen/", views.loeschen, name="loeschen"),
]
