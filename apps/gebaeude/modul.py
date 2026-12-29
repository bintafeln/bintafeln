"""Beschreibung des Moduls Gebäude für den Modulrahmen (ADR 0049, ADR 0212). Ohne
Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    from apps.gebaeude import ablauf, energie, vorheizen

    # Die Seite gibt es nur, wenn die Tafel die Geräte der Türfreigabe zugeordnet hat (ADR 0214)
    tuer = ([("gebaeude.einrichten",
              eintrag("Rufnummern der Türfreigabe", "gebaeude:tuerfreigabe"))]
            if ablauf.tuer_eingerichtet() else [])  # fmt: skip
    # Die Seite „Energie“ erst, wenn ein Stromzähler zugeordnet ist (ADR 0232)
    strom = ([("gebaeude.sehen", eintrag("Energie", "gebaeude:energie"))]
             if energie.eingerichtet() else [])  # fmt: skip
    # Die Seite „Schranke“ erst, wenn eine Taste dorthin gelegt ist (ADR 0244)
    schranke = ([("gebaeude.sehen", eintrag("Schranke", "gebaeude:schranke"))]
                if ablauf.schranke_eingerichtet() else [])  # fmt: skip
    # „Raum vorheizen“ erst, wenn etwas zum Heizen freigegeben ist (ADR 0252)
    vorheizen_ = ([("gebaeude.vorheizen", eintrag("Raum vorheizen", "gebaeude:vorheizen_jetzt"))]
                  if vorheizen.eingerichtet() else [])  # fmt: skip
    return [
        ("Gebäude", [
            ("gebaeude.sehen", eintrag("Heizung", "gebaeude:heizung")),
            *vorheizen_,
            ("gebaeude.sehen", eintrag("Fenster und Türen", "gebaeude:fenster")),
            ("gebaeude.fenster", eintrag("Fenster und Türen", "gebaeude:fenster")),
            ("gebaeude.sehen", eintrag("Kundenmonitore", "gebaeude:schalter")),
            *schranke,
            ("gebaeude.sehen", eintrag("Batterien", "gebaeude:batterien")),
            *strom,
        ]),
        ("Einstellungen/Gebäude", [
            ("gebaeude.einrichten", eintrag("Home Assistant und Geräte", "gebaeude:einrichten")),
            *tuer,
        ]),
    ]  # fmt: skip


def startseite(request):
    """Offene Fenster und Türen oben im Kasten der Begrüßung – für alle, die sie sehen dürfen."""
    from django.template.loader import render_to_string

    from apps.gebaeude import ablauf
    from apps.konten import rollen

    if not (rollen.hat_recht(request.user, "gebaeude.fenster")
            or rollen.hat_recht(request.user, "gebaeude.sehen")):  # fmt: skip
        return ""
    offen = ablauf.offene_fenster()
    if not offen:
        return ""
    return render_to_string("gebaeude/_startseite.html", {"offen": offen}, request=request)


def fristen():
    from apps.gebaeude import ablauf

    ablauf.fristen()


def anleitung(request):
    """Teil B der Betriebsanleitung: Stand der Verbindung und Zahl der Geräte – nie der
    Schlüssel (ADR 0213)."""
    from django.utils import timezone

    from apps.gebaeude import ablauf
    from apps.gebaeude.models import GebaeudeEinstellungen, Geraet

    e = GebaeudeEinstellungen.laden()
    stand = {None: "hat sich noch nie gemeldet", True: "verbunden",
             False: "meldet sich zurzeit nicht"}[ablauf.verbunden()]  # fmt: skip
    if e.letzter_kontakt:
        kontakt = timezone.localtime(e.letzter_kontakt)
        stand += f"; letzte Meldung am {kontakt:%d.%m.%Y} um {kontakt:%H:%M} Uhr"
    if not e.schluessel_hash:
        schluessel = "keiner – Home Assistant kann sich nicht anmelden"
    else:
        schluessel = f"erzeugt am {timezone.localtime(e.schluessel_vom):%d.%m.%Y}"
    geraete = Geraet.objects.count()
    return [("Home Assistant", [
        ("Verbindung", stand),
        ("Schlüssel", schluessel + " (der Schlüssel selbst steht nur in Home Assistant)"),
        ("Geräte", f"{geraete} gemeldet, davon {ablauf.sichtbare().count()} auf der Seite, "
         f"{Geraet.objects.filter(schaltbar=True).count()} zum Schalten freigegeben"),
        ("Türfreigabe per Anruf", "eingerichtet – die Rufnummern stehen in Home Assistant und "
         "als Kopie in bintafeln" if ablauf.tuer_eingerichtet() else "nicht eingerichtet"),
    ])]  # fmt: skip


def schnellzugriff(request):
    """Knopf „Raum vorheizen“ im Schnellzugriff der Startseite – für alle mit dem Recht dazu,
    sobald etwas zum Vorheizen freigegeben ist (ADR 0252)."""
    from django.urls import reverse

    from apps.core.module import Knopf
    from apps.gebaeude import vorheizen
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "gebaeude.vorheizen") or not vorheizen.eingerichtet():
        return []
    return [Knopf("🔥 Raum vorheizen", reverse("gebaeude:vorheizen_jetzt"), "start-vorheizen")]


MODUL = Modul(
    kennung="gebaeude",
    titel="Gebäude",
    beschreibung="Heizung, Fenster und Türen, Schalter und Stromverbrauch aus Home Assistant: "
    "ansehen, schalten und sehen, was offen steht",
    app_label="gebaeude",
    pfade=("/gebaeude/",),
    schnellzugriff=schnellzugriff,
    rechte=(
        (
            "gebaeude.fenster",
            "Offene Fenster und Türen sehen",
            "Zeigt auf der Seite und auf der Startseite, welche Fenster und Türen offen stehen – "
            "z. B. für alle, die abends als Letzte gehen.",
        ),
        (
            "gebaeude.schranke_protokoll",
            "Schranke: sehen, wer wann geöffnet hat",
            "Zeigt auf der Seite „Schranke“ bei jeder Schranke, wer sie zuletzt geöffnet hat, und "
            "daneben die letzten Öffnungen mit Datum, Uhrzeit und Person. Zunächst nur für den "
            "Admin.",
        ),
        (
            "gebaeude.fenster_zeit",
            "Fenster und Türen: Zeit der letzten Änderung sehen",
            "Zeigt auf der Seite „Fenster und Türen“ bei jedem Fenster und jeder Tür, wann es "
            "zuletzt geöffnet oder geschlossen wurde. Zunächst nur für den Admin.",
        ),
        (
            "gebaeude.sehen",
            "Heizung, Licht und Stromverbrauch sehen",
            "Die ganze Seite mit allen freigegebenen Geräten und Werten, dazu die Seite "
            "„Batterien“ mit dem Ladestand. Wer das darf, kann auch freigegebene Tasten "
            "drücken, z. B. die Schranke oder ein Tor öffnen.",
        ),
        (
            "gebaeude.schalten",
            "Heizung und Licht schalten",
            "Heizung wärmer, kälter, an und aus; Licht und Schalter an und aus. Jeder "
            "Schaltvorgang steht mit Namen im Änderungsprotokoll. Zusätzlich zum Sehen.",
        ),
        (
            "gebaeude.vorheizen",
            "Räume vorheizen",
            "Auf der Seite „Raum vorheizen“ eintragen, wann man da ist und welche Heizkörper oder "
            "Komfortschaltungen dann warm sein sollen – einmal oder jede Woche. bintafeln schaltet "
            "je nach Außentemperatur rechtzeitig ein. Zunächst nur für den Admin.",
        ),
        (
            "gebaeude.batterie_warnung",
            "Batteriewarnungen bekommen",
            "Liegt eine Batterie unter der eingestellten Grenze oder meldet sie danach keinen "
            "Wert mehr, kommt eine Eule in die Kopfzeile, bis man „Gelesen“ bestätigt. "
            "Danach erinnert sie nach den eingestellten Tagen erneut, solange die Batterie zu "
            "schwach ist. Wer Nachrichten aufs Handy eingeschaltet hat, bekommt sie auch dort.",
        ),
        (
            "gebaeude.einrichten",
            "Home Assistant verbinden und Geräte einrichten",
            "Schlüssel erzeugen und sperren, Geräte benennen, zeigen und zum Schalten freigeben. "
            "Dazu die Rufnummern der Türfreigabe sehen, eintragen und entfernen – wer das darf, "
            "vergibt dauerhaft Zutritt zum Gelände.",
        ),
    ),
    kapitel=(
        (
            "gebaeude",
            "Gebäude: Heizung, Fenster, Energie (Home Assistant)",
            (
                "gebaeude.fenster",
                "gebaeude.sehen",
                "gebaeude.vorheizen",
                "gebaeude.batterie_warnung",
                "gebaeude.einrichten",
            ),
        ),
    ),  # fmt: skip
    menue=menue,
    begruessung=startseite,
    fristen=fristen,
    anleitung=anleitung,
    kopfzeile="gebaeude/_batterie_eule_platz.html",
    sicherung_ausgenommen=(
        "gebaeude.auftrag",
        "gebaeude.batterieruhe",
        "gebaeude.batteriepush",
        "gebaeude.leistungswert",
        "gebaeude.temperaturwert",
    ),
)
