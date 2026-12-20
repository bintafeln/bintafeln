"""Beschreibung des Moduls Aufruf für den Modulrahmen (ADR 0049). Ohne Datenbankzugriff."""

from apps.core.mailuebersicht import Mail
from apps.core.module import Modul


def einlass(haushalt, heute, stelle):
    from apps.aufruf import ablauf

    return ablauf.einlass(haushalt, heute, stelle)


def ausweis_qr(haushalt):
    from apps.aufruf import handy

    return handy.ausweis_qr(haushalt)


def auskunft_haushalt(haushalt, pdf):
    from django.utils import timezone

    from apps.aufruf.models import HandyCode, HandyZugang

    handys = HandyZugang.objects.filter(kundennummer=haushalt.kundennummer)
    code = HandyCode.objects.filter(kundennummer=haushalt.kundennummer).first()
    if not handys and not code:
        return
    pdf.ueberschrift("Wartezeit aufs Handy")
    if handys:
        pdf.tabelle(["Eingerichtet", "Zuletzt angesehen", "Push", "Gerät"], [
            [f"{timezone.localtime(z.eingerichtet_am):%d.%m.%Y}",
             f"{timezone.localtime(z.zuletzt_am):%d.%m.%Y %H:%M}" if z.zuletzt_am else "–",
             "an" if z.push_adresse else "aus", z.geraet or "–"] for z in handys
        ], breiten=[0.18, 0.25, 0.1, 0.47])  # fmt: skip
    if code:
        pdf.absatz(f"QR-Code auf dem Ausweis, erzeugt am "
                   f"{timezone.localtime(code.erstellt_am):%d.%m.%Y}.")  # fmt: skip


def bildschirme():
    from apps.aufruf import views_vorschau

    return views_vorschau.bildschirme()


def auf_monitor(request, inhalt, daten):
    from apps.aufruf import uebernahme

    return uebernahme.steuer_html(request, inhalt, daten)


def menue(eintrag):
    return [
        ("Statistik und Listen", [
            ("aufruf.nutzung", eintrag("Nutzung von Handy und Kiosk", "aufruf:nutzung")),
        ]),
        ("Einstellungen/Monitore", [
            ("einstellungen.aufruf", eintrag("Aufruf, Monitor und Kiosk", "aufruf:einstellungen")),
        ]),
    ]  # fmt: skip


MODUL = Modul(
    kennung="aufruf",
    mails=(
        Mail("Aufruf-Reihenfolge nach der Ausgabe",
             "Nach Abschluss der Ausgabe, wenn in den Aufruf-Einstellungen eine Adresse steht.",
             "Die dort eingetragene Adresse (nur Kundennummern, als CSV).",
             ("Aufruf, Monitor und Kiosk", "aufruf:einstellungen", "einstellungen.aufruf")),
    ),
    titel="Aufruf",
    beschreibung="Kundennummern der Reihe nach aufrufen: Monitor, Handy-Steuerung, Kiosk",
    app_label="aufruf",
    pfade=("/aufruf/", "/warten/"),
    weitere_urls=(("/warten/", "apps.aufruf.urls_warten"),),
    rechte=(
        ("aufruf.steuern", "Kunden aufrufen (Steuerung, Handy), zu spät Gekommene einsortieren",
         "Sieht nur Kundennummern, keine Namen."),
        ("einstellungen.aufruf", "Aufruf einstellen: Monitor, Infos, Anzeige-Links", ""),
        ("aufruf.monitor_uebernehmen",
         "Kundenmonitor vorübergehend für etwas anderes nutzen (z. B. Finanzbericht)",
         "Die Kunden sehen dann statt des Aufrufs die andere Seite – nur außerhalb der Ausgabe. "
         "Zunächst nur der Admin."),
        ("aufruf.nutzung", "Nutzung von „Wartezeit aufs Handy“ und Kiosk ansehen",
         "Nur Zahlen je Tag und Ausgabestelle, nie einzelne Kunden. Zunächst nur der Admin."),
        ("aufruf.vorschau", "Kundenmonitore als kleine Vorschau sehen",
         "Z. B. neben dem Schalter des Monitors unter „Gebäude → Kundenmonitore“; "
         "zeigt nur Kundennummern, ohne den Schlüssel des Monitors."),
    ),
    vorgaben={"Büro": ("aufruf.steuern", "aufruf.vorschau"), "Ausgabestelle": ("aufruf.steuern",)},
    kapitel=(
        ("aufruf", "Aufruf: Kundennummern aufrufen, Monitor und Kiosk",
         ("aufruf.steuern", "einstellungen.aufruf")),
    ),
    menue=menue,
    einlass=einlass,
    ausweis_qr=ausweis_qr,
    bildschirme=bildschirme,
    auf_monitor=auf_monitor,
    auskunft_haushalt=auskunft_haushalt,
    seitenleiste="aufruf/_leiste_platz.html",
    sicherung_bereich="kunden",
    sicherung_ausgenommen=("aufruf.aufruftag", "aufruf.kioskmeldung", "aufruf.monitoruebernahme"),
)  # fmt: skip
