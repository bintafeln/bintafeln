"""Beschreibung des Moduls Touren für den Modulrahmen (ADR 0049, ADR 0147, ADR 0148). Ohne
Datenbankzugriff."""

from apps.core.benachrichtigung import Art, Empfaengerwahl
from apps.core.mailuebersicht import Mail
from apps.core.module import Modul


def menue(eintrag):
    """Alles zu den Touren steht im Abschnitt „Touren“ des Bereichs „Dienstpläne und Touren“ –
    auch das, was die Fahrdienstleitung einrichtet. Unter „Dienstpläne und Touren → Einstellungen“
    bleibt nur, was der Admin entscheidet (Mailversand, Karte, Aufbewahrung)."""
    from apps.touren.models import TourenEinstellungen

    eco = []
    if TourenEinstellungen.laden().eco_link:
        # „fremd“: führt zu einer fremden Seite. Das PDF-Fenster der App (pdf_fenster.js) lässt
        # solche Links in Ruhe, sonst versuchte es, die fremde Seite als PDF zu laden.
        eco = [("touren.fahren", eintrag("ECO-Plattform", "touren:eco", extern=True) | {
            "fremd": True})]  # fmt: skip
    return [
        ("Dienstpläne und Touren/Touren", [
            ("touren.fahren", eintrag("Touren heute", "touren:heute", genau=True)),
            ("touren.fahren", eintrag("Mein Fahrzeug", "touren:mein_fahrzeug")),
            ("touren.planen", eintrag("Touren planen", "touren:touren")),
            ("touren.stationen", eintrag("Stationen", "touren:stationen")),
            # dieselbe Seite wie „Ausgabestelle → Schließzeiten“ (ADR 0289)
            ("touren.schliesszeiten", eintrag("Schließzeiten", "touren:schliesszeiten")),
            ("touren.lieferscheine", eintrag("Lieferscheine", "touren:lieferscheine")),
            ("touren.fahrten", eintrag("Fahrtenbuch", "touren:fahrten", genau=True)),
            ("touren.fahrten", eintrag("Meldungen zum Fahrzeug", "touren:meldungen")),
            ("touren.statistik", eintrag("Statistik", "touren:statistik")),
            ("touren.planen", eintrag("Einrichten: Warengruppen, Fahrzeuge, Zentrale",
                                      "touren:einrichten")),
            *eco,
        ]),
        ("Einstellungen/Touren", [
            ("einstellungen.touren", eintrag("Touren: Mailversand, Karte und Aufbewahrung",
                                             "touren:einstellungen")),
        ]),
    ]  # fmt: skip


def suchen(benutzer, begriff, grenze):
    from django.db.models import Q
    from django.urls import reverse

    from apps.konten import rollen
    from apps.touren.models import Station

    if not rollen.hat_recht(benutzer, "touren.stationen"):
        return []
    treffer = Station.objects.filter(
        Q(name__icontains=begriff)
        | Q(kette__icontains=begriff)
        | Q(strasse__icontains=begriff)
        | Q(ort__icontains=begriff)
        | Q(ortsteil__icontains=begriff)
        | Q(kennung__iexact=begriff)
    )[: grenze + 1]
    return [(s.name, reverse("touren:station", args=[s.pk]),
             f"Station · {s.get_art_display()} · {s.anschrift}") for s in treffer]  # fmt: skip


def datenimport(request):
    """Der Import der Stationen steht auf der Seite „Daten importieren“."""
    from django.urls import reverse

    from apps.konten import rollen

    wege = []
    if not rollen.hat_recht(request.user, "touren.importieren"):
        return wege
    wege.append({"titel": "Stationen der Touren", "url": reverse("touren:importieren"),
                 "beschreibung": "Märkte, Bäckereien, Lieferanten und andere Stationen aus "
                 "einer CSV-Datei (stationen.csv) anlegen oder aktualisieren."})  # fmt: skip
    wege.append({"titel": "Stationsfolgen der Touren",
                 "url": reverse("touren:touren_importieren"),
                 "beschreibung": "Welche Stationen jede Tour in welcher Reihenfolge anfährt "
                 "(tourstationen.csv)."})  # fmt: skip
    return wege


def tour_heute(request):
    """Wer heute eine Tour fährt, hat sie auf der Startseite gleich unter der Begrüßung, noch vor
    dem Schnellzugriff: ein Tipp bis zur Navigation. Ist die Fahrt schon beendet, steht sie dort
    nicht mehr."""
    from django.template.loader import render_to_string
    from django.utils import timezone

    from apps.konten import rollen
    from apps.touren import ablauf
    from apps.touren.models import Fahrt

    if not rollen.hat_recht(request.user, "touren.fahren"):
        return ""
    heute = timezone.localdate()
    beendet = set(Fahrt.objects.filter(datum=heute, beendet_am__isnull=False)
                  .values_list("tour_id", flat=True))  # fmt: skip
    touren = [t for t in ablauf.meine(request.user, heute) if t.pk not in beendet]
    if not touren:
        return ""
    return render_to_string("touren/_tour_heute.html", {"touren": touren}, request=request)


def kalender(benutzer, von, bis):
    """Termine in der Werkstatt zu offenen Meldungen zum Fahrzeug im Kalender – für alle, die das
    Fahrtenbuch und die Meldungen führen."""
    from apps.konten import rollen
    from apps.touren import meldungen

    if not rollen.hat_recht(benutzer, "touren.fahrten"):
        return None
    return [] if von is None else meldungen.kalender(von, bis)


def startseite(request):
    """Die Fahrdienstleitung sieht auf der Startseite die offenen Meldungen zum Fahrzeug
    (ADR 0155) und Fahrzeuge, deren TÜV naht und für die noch kein Termin bestätigt ist
    (ADR 0160)."""
    from django.template.loader import render_to_string

    from apps.konten import rollen
    from apps.touren import meldungen, tuev

    offen, tuev_offen = [], []
    if rollen.hat_recht(request.user, "touren.fahrten"):  # Fahrdienstleitung
        offen = meldungen.mit_wahl(meldungen.offene()[:20])
        tuev_offen = tuev.offene()
    if not offen and not tuev_offen:
        return ""
    return render_to_string("touren/_startseite.html", {
        "meldungen": offen, "tuev": tuev_offen}, request=request)  # fmt: skip


def fristen():
    from apps.touren import (
        ablauf,
        anfahrten,
        ausgabestellen,
        fahrten,
        lieferscheine,
        meldungen,
        nachrichten,
        start,
        strecke,
        zusatz,
    )

    fahrten.fristen_anwenden()
    zusatz.fristen_anwenden()
    meldungen.fristen_anwenden()
    anfahrten.fristen_anwenden()
    ablauf.fristen_anwenden()
    lieferscheine.fristen_anwenden()
    start.fristen_anwenden()
    nachrichten.fristen_anwenden()
    strecke.fristen_anwenden()
    ausgabestellen.abgleichen()  # Ausgabestellen als Stationen aktuell halten (ADR 0171)


def regelmaessig():
    from apps.touren import schliessung, tuev

    return schliessung.benachrichtigen() + tuev.erinnern()


def eintrag_seite(request, art, eintrag):
    """Unter einer Schließzeit: welche Touren an der Ausgabestelle halten und ob sie ausfallen
    (ADR 0234)."""
    if art != "schliesszeiten" or not eintrag.pk:
        return ""
    from django.template.loader import render_to_string

    from apps.core import herkunft
    from apps.konten import rollen
    from apps.touren import schliessung

    return render_to_string("touren/_schliessung.html", {
        "s": eintrag, "zeilen": schliessung.betroffene(eintrag),
        "station": schliessung.station_von(eintrag),
        "darf": rollen.hat_recht(request.user, "touren.planen"),
        "anhang": herkunft.anhaengen("", herkunft.von(request)),
    }, request=request)  # fmt: skip


def liste_ersatz(art):
    """Die Schließzeiten der Ausgabestellen stehen mit denen der anderen Stationen auf einer
    Seite (ADR 0289): Die Liste des Kerns führt dorthin."""
    if art != "schliesszeiten":
        return None
    from django.urls import reverse

    return reverse("touren:schliesszeiten_stellen")


def auskunft_mitarbeiter(benutzer, pdf):
    from django.db.models import Q

    from apps.touren.models import Fahrt, Fahrzeugmeldung, Lieferschein, StationsAnmerkung, Tour

    touren = Tour.objects.filter(personen__konto=benutzer).distinct()
    scheine = Lieferschein.objects.filter(erstellt_von=benutzer)
    fahrten = Fahrt.objects.filter(Q(begonnen_von=benutzer) | Q(beendet_von=benutzer))
    gemeldet = Fahrzeugmeldung.objects.filter(gemeldet_von=benutzer)
    anmerkungen = StationsAnmerkung.objects.filter(von=benutzer).select_related("station")
    if not touren and not scheine and not fahrten and not gemeldet and not anmerkungen:
        return
    pdf.ueberschrift("Touren")
    pdf.tabelle(
        ["Anmerkung zu einer Station", "Station", "Text"],
        [[f"{x.am:%d.%m.%Y}", x.station.name, x.text] for x in anmerkungen],
        breiten=[0.25, 0.25, 0.5],
    )
    pdf.tabelle(
        ["Zum Fahrzeug gemeldet", "Fahrzeug", "Meldung"],
        [[f"{x.gemeldet_am:%d.%m.%Y}", x.fahrzeug_name, f"{x.get_art_display()}: {x.text}"]
         for x in gemeldet],
        breiten=[0.25, 0.25, 0.5],
    )  # fmt: skip
    pdf.tabelle(
        ["Fahrt begonnen oder beendet", "Tour", "Fahrzeug", "km"],
        [[f"{x.datum:%d.%m.%Y}", x.tour_name, x.fahrzeug_name,
          "" if x.km is None else str(x.km)] for x in fahrten],
        breiten=[0.3, 0.3, 0.25, 0.15],
    )  # fmt: skip
    pdf.tabelle(
        ["Lieferschein unterschrieben", "Datum", "Station"],
        [[f"Nr. {ls.nummer}", f"{ls.datum:%d.%m.%Y}", ls.station_name] for ls in scheine],
        breiten=[0.3, 0.2, 0.5],
    )
    pdf.tabelle(
        ["Tour", "Am", "Geschickt am"],
        [[t.name, f"{t.datum:%d.%m.%Y}" if t.datum else "regelmäßig",
          f"{t.gesendet_am:%d.%m.%Y}" if t.gesendet_am else ""] for t in touren],
        breiten=[0.5, 0.25, 0.25],
    )  # fmt: skip


def _faehrt(benutzer):
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, "touren.fahren")


def _fahrdienstleitung():
    from apps.core.benachrichtigung import mit_recht

    return mit_recht("touren.fahrten")


def _fahrdienstleitung_darf(benutzer):
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, "touren.fahrten")


def _schliesszeiten_leute():
    from apps.core.benachrichtigung import mit_recht

    return mit_recht("touren.schliesszeiten")


def _schliesszeiten_darf(benutzer):
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, "touren.schliesszeiten")


def _tuev_offen(schluessel):
    from apps.touren import tuev

    return tuev.offen(schluessel)


def _tour_offen(schluessel):
    from apps.touren import ablauf

    return ablauf.tour_offen(schluessel)


MODUL = Modul(
    kennung="touren",
    titel="Touren",
    beschreibung="Abholtouren fürs Handy: Stationen (Märkte, Bäckereien, Lieferanten …) in "
    "Fahrtreihenfolge mit Navigation in Google Maps; Besetzung aus dem Fahrerplan oder eigene "
    "und kurzfristige Touren; Lieferscheine mit Unterschrift am Handy, als PDF per E-Mail an "
    "die Station; Import aus CSV",
    app_label="touren",
    pfade=("/touren/",),
    rechte=(
        ("touren.fahren", "Touren sehen und fahren",
         "Die Touren des Tages mit Stationen, Besetzung und Navigation."),
        ("touren.besetzung", "Besetzung jeder Tour beim Start bestätigen und ändern",
         "Ohne dieses Recht geht das nur für Touren, auf denen man an dem Tag selbst eingetragen "
         "ist. Eine Änderung steht für den Tag als Ersatz im Fahrerplan."),
        ("touren.stationen", "Stationen sehen und hinnavigieren",
         "Liste und Angaben der Stationen mit Anfahrt und Navigation (Google Maps)."),
        ("touren.planen", "Touren planen",
         "Stationsfolgen festlegen, eigene und kurzfristige Touren anlegen und an die Fahrer "
         "schicken."),
        ("touren.stationen_bearbeiten", "Stationen anlegen, bearbeiten und löschen",
         "Ins Adressbuch übertragen nur zusammen mit „Adressen anlegen und bearbeiten“."),
        ("touren.importieren", "Stationen und Stationsfolgen aus Dateien importieren",
         "Viele Stationen oder ganze Stationsfolgen auf einmal aus einer CSV-Datei anlegen und "
         "ändern (Seite „Daten importieren“). Zunächst hat das nur der Admin."),
        ("touren.schliesszeiten", "Schließzeiten der Stationen eintragen",
         "Wann belieferte Einrichtungen und andere Stationen geschlossen haben und ob die Tour "
         "dann ausfällt oder nur der Halt entfällt."),
        ("touren.lieferschein", "Lieferscheine ausfüllen und unterschreiben",
         "An einer Station den Lieferschein ausfüllen; die eigenen Lieferscheine ansehen."),
        ("touren.lieferscheine", "Alle Lieferscheine ansehen, nachsenden und löschen", ""),
        ("touren.fahrten", "Fahrtenbuch und Meldungen zum Fahrzeug",
         "Alle Fahrten mit Fahrzeug, Besetzung und Kilometerstand ansehen und berichtigen; "
         "Meldungen der Fahrer zum Fahrzeug auf der Startseite sehen und abhaken."),
        ("touren.statistik", "Statistik der Touren ansehen",
         "Mengen, Fahrten und Kilometer je Monat, Tour, Station und Fahrzeug – nie je Person."),
        ("einstellungen.touren", "Touren einstellen: Mailversand, Karte und Aufbewahrung",
         "Warengruppen, Fahrzeuge und die Zentrale richtet ein, wer Touren plant."),
    ),
    vorgaben={"Büro": ("touren.fahren", "touren.besetzung", "touren.stationen", "touren.planen",
                       "touren.stationen_bearbeiten", "touren.schliesszeiten",
                       "touren.lieferschein",
                       "touren.lieferscheine", "touren.fahrten", "touren.statistik"),
              "Fahrer": ("touren.fahren", "touren.stationen", "touren.lieferschein"),
              "Beifahrer": ("touren.fahren", "touren.stationen", "touren.lieferschein")},
    mails=(
        Mail("Touren: Lieferschein",
             "Sobald unterwegs ein Lieferschein unterschrieben wird, oder beim Nachsenden.",
             "Die Station: ihre „E-Mail für Lieferscheine“, sonst ihre E-Mail. Sonst niemand.",
             ("Touren: Mailversand, Karte und Aufbewahrung", "touren:einstellungen",
              "einstellungen.touren")),
    ),
    kapitel=(("touren", "Touren: unterwegs, Stationen, Planung",
              ("touren.fahren", "touren.stationen")),),
    benachrichtigungen=(
        Art("touren_tour", "Touren: Tour für Sie eingetragen",
            "Die Stationen der Tour mit einem Link zur Navigation.",
            fuer=_faehrt, offen=_tour_offen,
            wann="Wenn die Fahrdienstleitung bei einer eigenen oder kurzfristigen Tour „An die "
            "Fahrer schicken“ drückt.",
            an="Die Personen, die bei der Tour unter „Wer fährt“ gewählt sind."),
        Art("touren_schliesszeit", "Touren: Schließzeit von unterwegs gemeldet",
            "Welche Station wann geschlossen ist, wer es gemeldet hat und was für die Touren "
            "vorerst eingetragen ist.",
            fuer=_schliesszeiten_darf,
            wann="Wenn die Mannschaft unterwegs an einer Station über „Schließzeiten“ eine "
            "Schließung meldet.",
            wahl=Empfaengerwahl(_schliesszeiten_leute, "alle mit dem Recht „Schließzeiten der "
                                "Stationen eintragen“")),
        Art("touren_tuev", "Touren: TÜV eines Fahrzeugs bald fällig",
            "Welches Fahrzeug, wann der TÜV fällig ist und ein Link zum Fahrzeug, um den Termin "
            "zu bestätigen.",
            fuer=_fahrdienstleitung_darf, offen=_tuev_offen,
            wann="Zwei Monate und noch einmal einen Monat vor dem „Nächsten TÜV“ eines Fahrzeugs "
            "– bis jemand „TÜV-Termin ist vereinbart“ bestätigt.",
            wahl=Empfaengerwahl(_fahrdienstleitung, "alle mit dem Recht „Fahrtenbuch und "
                                "Meldungen zum Fahrzeug“")),
    ),
    menue=menue,
    liste_ersatz=liste_ersatz,
    suchen=suchen,
    datenimport=datenimport,
    startseite=startseite,
    kalender=kalender,
    startseite_oben=tour_heute,
    kopfzeile="touren/_heuler_platz.html",
    fristen=fristen,
    regelmaessig=regelmaessig,
    eintrag_seite=eintrag_seite,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    sicherung_bereich="mitarbeitende",
    sicherung_ausgenommen=("touren.strecke",),  # gemerkte Entfernungen, ADR 0245
)  # fmt: skip
