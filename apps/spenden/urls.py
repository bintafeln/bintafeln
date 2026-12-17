from django.urls import path

from apps.spenden import views, views_anschrift, views_versand

app_name = "spenden"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("entwicklung/", views.entwicklung, name="entwicklung"),
    path("spalten/", views.spalten, name="spalten"),
    path("neu/", views.bearbeiten, name="neu"),
    path("spender-namen/", views.spender_namen, name="spender_namen"),
    path("import/", views.importieren_ansicht, name="importieren"),
    path("<int:pk>/", views.bearbeiten, name="bearbeiten"),
    path("<int:pk>/spender/", views.spender_adresse, name="spender_adresse"),
    path("<int:pk>/loeschen/", views.loeschen, name="loeschen"),
    path("adresse/<int:pk>/loeschen/", views.mehrere_loeschen, name="mehrere_loeschen"),
    path("<int:pk>/versand/", views.versand_vermerk, name="versand_vermerk"),
    path("<int:pk>/anmerkung/", views.anmerkung, name="anmerkung"),
    path("<int:pk>/verschicken/", views_versand.versenden, name="versenden"),
    path("<int:pk>/verschicken/vorschau/", views_versand.vorschau, name="versand_vorschau"),
    path("<int:pk>/verschicken/ergebnis/", views_versand.ergebnis, name="versand_ergebnis"),
    path("bestaetigungen/<int:nummer>/brief/", views_versand.brief, name="versand_brief"),
    path("bestaetigungen/", views.bestaetigungen, name="bestaetigungen"),
    path("anschrift/", views_anschrift.liste, name="anschrift"),
    path("anschrift/vorschau/", views_anschrift.vorschau, name="anschrift_vorschau"),
    path("anschrift/senden/", views_anschrift.senden, name="anschrift_senden"),
    path("anschrift/<int:pk>/email/", views_anschrift.email, name="anschrift_email"),
    path("bestaetigungen/ausstellen/", views.ausstellen, name="ausstellen"),
    path("bestaetigungen/pdf/", views.pdf, name="pdf"),
    path("bestaetigungen/<int:nummer>/stornieren/", views.stornieren, name="stornieren"),
    path(
        "bestaetigungen/<int:nummer>/loeschen/",
        views.bestaetigung_loeschen,
        name="bestaetigung_loeschen",
    ),
    path(
        "bestaetigungen/<int:nummer>/unterschreiben/",
        views.neu_unterschreiben,
        name="neu_unterschreiben",
    ),
    path("bestaetigungen/unterschrift/", views.unterschrift, name="unterschrift"),
    path("bestaetigungen/unterschrift/bild/", views.unterschrift_bild, name="unterschrift_bild"),
    path("einstellungen/", views.einstellungen, name="einstellungen"),
    path("einstellungen/stempel/", views.stempel, name="stempel"),
    path("einstellungen/stempel/bild/", views.stempel_bild, name="stempel_bild"),
    path("dankesbriefe/", views.dank, name="dank"),
    path("belege/", views.belege, name="belege"),
    path("belege/<int:pk>/", views.beleg, name="beleg"),
]
