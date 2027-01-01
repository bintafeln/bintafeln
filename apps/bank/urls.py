from django.urls import path

from apps.bank import views, views_datev, views_finanzbericht, views_rechnungen

app_name = "bank"

urlpatterns = [
    path("", views.umsaetze, name="umsaetze"),
    path("eindeutige/", views.eindeutige, name="eindeutige"),
    path("doppelte-spenden/", views.doppelte_spenden, name="doppelte_spenden"),
    path("spenden-ohne-umsatz/", views.spenden_ohne_umsatz, name="spenden_ohne_umsatz"),
    path("hinweise/", views.hinweise, name="hinweise"),
    path("lastschriften/", views.lastschriften, name="lastschriften"),
    path("lastschriften/neu/", views.lastschriften_neu, name="lastschriften_neu"),
    path("lastschriften/<int:pk>/", views.lastschriftlauf, name="lastschriftlauf"),
    path("spenden-auswaehlen/", views.spenden_auswaehlen, name="spenden_auswaehlen"),
    path(
        "spenden-auswaehlen/angehakte/", views.angehakte_als_spenden, name="angehakte_als_spenden"
    ),
    path("kategorien/", views.kategorien_pflegen, name="kategorien"),
    path("kategorien/<int:pk>/", views.kategorie, name="kategorie"),
    path("kategorien/neu/", views.kategorie_neu, name="kategorie_neu"),
    path("umsatz/<int:pk>/kategorie/", views.kategorie_setzen, name="kategorie_setzen"),
    path("umsatz/<int:pk>/gegenbuchung/", views.gegenbuchung, name="gegenbuchung"),
    path("umsaetze/kategorie/", views.kategorien_sammeln, name="kategorien_sammeln"),
    path("umsatz/<int:pk>/", views.umsatz, name="umsatz"),
    path("rechnungen/", views_rechnungen.liste, name="rechnungen"),
    path("rechnungen/vorschlaege/", views_rechnungen.vorschlaege, name="rechnungen_vorschlaege"),
    path("rechnungen/<int:pk>/zuordnen/", views_rechnungen.zuordnen, name="rechnung_zuordnen"),
    path("rechnungen/<int:pk>/loesen/", views_rechnungen.loesen, name="rechnung_loesen"),
    path("rechnungen/<int:pk>/entfernen/", views_rechnungen.entfernen, name="rechnung_entfernen"),
    path("zuletzt/", views.zuletzt, name="zuletzt"),
    path("umsatz/<int:pk>/aendern/", views.umsatz_aendern, name="umsatz_aendern"),
    path("umsatz/<int:pk>/loeschen/", views.umsatz_loeschen, name="umsatz_loeschen"),
    path("umsatz/<int:pk>/spende/", views.spende, name="spende"),
    path("umsatz/<int:pk>/anschrift/", views.anschrift_eintragen, name="anschrift_eintragen"),
    path("umsatz/<int:pk>/zuordnung/", views.loesen, name="loesen"),
    path("umsatz/<int:pk>/personen/", views.personen_zuordnen, name="personen_zuordnen"),
    path("umsatz/<int:pk>/kategorien/", views.kategorien_aufteilen, name="kategorien_aufteilen"),
    path("umsatz/<int:pk>/spender/", views.spender_aufteilen, name="spender_aufteilen"),
    path("personalkosten/", views.personalkosten_liste, name="personalkosten"),
    path("finanzbericht/", views_finanzbericht.vorbereiten, name="finanzbericht"),
    path(
        "finanzbericht/keine-umbuchung/",
        views_finanzbericht.keine_umbuchung,
        name="finanzbericht_keine_umbuchung",
    ),
    path("finanzbericht/zeigen/", views_finanzbericht.praesentation, name="finanzbericht_zeigen"),
    path("finanzbericht/pdf/", views_finanzbericht.pdf, name="finanzbericht_pdf"),
    path(
        "umsatz/<int:pk>/sammellastschrift/", views.sammellastschrift, name="sammellastschrift"
    ),  # fmt: skip
    path(
        "umsatz/<int:pk>/lastschriften/",
        views.lastschriften_zuordnen,
        name="lastschriften_zuordnen",
    ),
    path("konto/<int:pk>/stand/", views.konto_stand, name="konto_stand"),
    path("ohne-bank/", views.kassen, name="kassen"),
    path("ohne-bank/namen/", views.kasse_namen, name="kasse_namen"),
    path("ohne-bank/<int:pk>/buchung/", views.kasse_buchung, name="kasse_buchung"),
    path("ohne-bank/<int:pk>/abrechnungen/", views.kasse_einnahmen, name="kasse_einnahmen"),
    path("einlesen/", views.einlesen_waehlen, name="einlesen"),
    path("konto/<int:pk>/einlesen/", views.kasse_import, name="kasse_import"),
    path(
        "einlesen/<int:pk>/zuruecknehmen/",
        views.einlesung_zuruecknehmen,
        name="einlesung_zuruecknehmen",
    ),
    path("einlesen/<int:pk>/pruefen/", views.einlesung_pruefen, name="einlesung_pruefen"),
    path("buchung/<int:pk>/", views.kasse_buchung_aendern, name="kasse_buchung_aendern"),
    path("beleg/<int:pk>/", views.beleg, name="beleg"),
    path("beleg/<int:pk>/entfernen/", views.beleg_weg, name="beleg_weg"),
    path("einstellungen/", views.einstellungen, name="einstellungen"),
    path("datev/", views_datev.export, name="datev"),
    path("datev/einstellungen/", views_datev.einstellungen, name="datev_einstellungen"),
    path("datev/konten/", views_datev.konten, name="datev_konten"),
    path("umsatz/<int:pk>/datev-konto/", views_datev.konto_setzen, name="datev_konto_setzen"),
    path("zugang/neu/", views.zugang_neu, name="zugang_neu"),
    path("zugang/<int:pk>/", views.zugang, name="zugang"),
    path("zugang/<int:pk>/stand/", views.zugang_stand, name="zugang_stand"),
    path("zugang/<int:pk>/abrufen/", views.schnell_abrufen, name="schnell_abrufen"),
    path("zugang/<int:pk>/abrufen/stand/", views.schnell_stand, name="schnell_stand"),
]
