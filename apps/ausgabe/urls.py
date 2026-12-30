from django.urls import path

from apps.ausgabe import (
    views,
    views_einladung,
    views_korrekturen,
    views_nachtragen,
    views_sonderaktion_nachtragen,
    views_sonderaktionen,
)

app_name = "ausgabe"

urlpatterns = [
    path("", views.empfang, name="empfang"),
    path("ausgabestelle/", views.ausgabestelle_waehlen, name="ausgabestelle"),
    path("fortschritt/", views.fortschritt, name="fortschritt"),
    path("heute/", views.heute_kachel, name="heute"),
    path("nachtragen/", views_nachtragen.seite, name="nachtragen"),
    path("haushalt/<path:kundennummer>/abholung/", views.abholung_eintragen, name="eintragen"),
    path("haushalt/<path:kundennummer>/ausnahme/", views.ausnahme_erteilen, name="ausnahme"),
    path("abholung/<int:pk>/zuruecknehmen/", views.abholung_zuruecknehmen, name="zuruecknehmen"),
    path("haushalt/<path:kundennummer>/einzahlung/", views.einzahlung, name="einzahlung"),
    path("haushalt/<path:kundennummer>/korrektur/", views.korrektur, name="korrektur"),
    path("buchung/<int:pk>/", views.buchung_aendern, name="buchung"),
    path("buchung/<int:pk>/loeschen/", views.buchung_loeschen, name="buchung_loeschen"),
    path("haushalt/<path:kundennummer>/notiz/", views.notiz, name="notiz"),
    path("notiz/<int:pk>/loeschen/", views.notiz_loeschen, name="notiz_loeschen"),
    path("haushalt/<path:kundennummer>/krank/", views.krank, name="krank"),
    path(
        "einzahlung/<int:pk>/zuruecknehmen/",
        views.einzahlung_zuruecknehmen,
        name="einzahlung_zuruecknehmen",
    ),
    path(
        "haushalt/<path:kundennummer>/sonderaktion/<int:aktion>/",
        views.sonderaktion_eintragen,
        name="sonderaktion_eintragen",
    ),
    path(
        "teilnahme/<int:pk>/zuruecknehmen/",
        views.teilnahme_zuruecknehmen,
        name="teilnahme_zuruecknehmen",
    ),
    path("sonderaktionen/", views_sonderaktionen.liste, name="sonderaktionen"),
    path("sonderaktionen/neu/", views_sonderaktionen.bearbeiten, name="sonderaktion_neu"),
    path("sonderaktionen/<int:pk>/", views_sonderaktionen.ansehen, name="sonderaktion"),
    path("sonderaktionen/<int:pk>/pdf/", views_sonderaktionen.pdf, name="sonderaktion_pdf"),
    path(
        "sonderaktionen/<int:pk>/nachtragen/",
        views_sonderaktion_nachtragen.seite,
        name="sonderaktion_nachtragen",
    ),
    path(
        "sonderaktionen/<int:pk>/nachtragen/<path:kundennummer>/",
        views_sonderaktion_nachtragen.einzeln,
        name="sonderaktion_nachtragen_einzeln",
    ),
    path(
        "sonderaktionen/<int:pk>/bearbeiten/",
        views_sonderaktionen.bearbeiten,
        name="sonderaktion_bearbeiten",
    ),
    path(
        "sonderaktionen/<int:pk>/loeschen/",
        views_sonderaktionen.loeschen,
        name="sonderaktion_loeschen",
    ),
    path("korrektur/<str:art>/<int:pk>/", views.korrektur_beantragen, name="korrektur_beantragen"),
    path("einladungen/", views_einladung.liste, name="einladungen"),
    path("einladungen/neu/", views_einladung.neu, name="einladung_neu"),
    path("einladungen/<int:pk>/", views_einladung.ansehen, name="einladung"),
    path("einladungen/<int:pk>/senden/", views_einladung.senden, name="einladung_senden"),
    path("einladungen/<int:pk>/aendern/", views_einladung.aendern, name="einladung_aendern"),
    path("einladungen/<int:pk>/stand/", views_einladung.stand, name="einladung_stand"),
    path("einladungen/<int:pk>/text/", views_einladung.text, name="einladung_text"),
    path(
        "einladungen/<int:pk>/uebersetzen/",
        views_einladung.uebersetzen,
        name="einladung_uebersetzen",
    ),
    path(
        "einladungen/<int:pk>/uebersetzen/<slug:sprache>/",
        views_einladung.uebersetzen_sprache,
        name="einladung_uebersetzen_sprache",
    ),
    path(
        "haushalt/<path:kundennummer>/einladungen/",
        views_einladung.abmelden,
        name="einladung_abmelden",
    ),
    path("korrekturen/", views_korrekturen.liste, name="korrekturen"),
    path(
        "korrekturen/<int:pk>/entscheiden/",
        views_korrekturen.entscheiden,
        name="korrektur_entscheiden",
    ),
    path("kasse/", views.kasse_ansehen, name="kasse"),
    path("einstellungen/", views.einstellungen, name="einstellungen"),
    path("schliesszeiten.pdf", views.schliesszeiten_pdf, name="schliesszeiten_pdf"),
]
