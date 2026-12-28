"""Beschreibung des Moduls Kalender für den Modulrahmen (ADR 0049, ADR 0250). Ohne
Datenbankzugriff."""

from apps.core.benachrichtigung import Art
from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Kalender", [
            ("kalender.sehen", eintrag("Kalender", "kalender:start", genau=True)),
            ("kalender.verwalten", eintrag("Kalender", "kalender:start", genau=True)),
            ("kalender.mein", eintrag("Mein Kalender", "kalender:start", genau=True)),
            ("kalender.sehen", eintrag("Termin eintragen", "kalender:termin_neu")),
            ("kalender.mein", eintrag("Termin eintragen", "kalender:termin_neu")),
        ]),
        ("Einstellungen/Kalender", [
            ("kalender.verwalten", eintrag("Kalender einrichten", "kalender:einrichten")),
        ]),
    ]  # fmt: skip


def _hat_kalender(benutzer) -> bool:
    from apps.kalender import termine

    return termine.hat_kalender(benutzer)


def _termin_da(schluessel: str) -> bool:
    """Gesammelte Erinnerung entfällt, wenn der Termin inzwischen gelöscht ist."""
    from apps.kalender.models import Termin

    pk = schluessel.split("-", 1)[0]
    return pk.isdigit() and Termin.objects.filter(pk=pk).exists()


def schnellzugriff(request):
    """Knopf „Mein Kalender“ im Schnellzugriff der Startseite – für alle, die einen Kalender
    sehen, auch nur „Mein Kalender“."""
    from django.urls import reverse

    from apps.core.module import Knopf

    if not _hat_kalender(request.user):
        return []
    return [Knopf("📅 Mein Kalender", reverse("kalender:start"), "start-kalender")]


def regelmaessig():
    from apps.kalender import abgleich, erinnerungen, nach_aussen

    abgleich.regelmaessig()
    nach_aussen.abgleichen()
    return erinnerungen.senden()


def mein_konto(request):
    """Kachel auf „Mein Konto“: der persönliche Abo-Link fürs Handy oder Outlook."""
    from django.template.loader import render_to_string

    from apps.kalender import erinnerungen, termine
    from apps.kalender.models import KalenderAbo

    if not termine.hat_kalender(request.user):
        return ""
    return render_to_string("kalender/_mein_konto.html", {
        "erinnern": erinnerungen.wuenscht(request.user),
        "einsaetze": termine.einsatz_quellen(request.user),
        "eigene_farben": termine.eigene_farben(request.user),
        "einsaetze_ziele": termine.einsaetze_ziele(request.user),
        "kalender_wahl": [(f"k{k.pk}", k.name) for k in termine.sichtbare(request.user)],
        "abo": KalenderAbo.objects.filter(benutzer=request.user).first(),
        "link": request.session.pop("kalender_abo_link", ""),
    }, request=request)  # fmt: skip


def auskunft_mitarbeiter(benutzer, pdf):
    from django.db.models import Q

    from apps.kalender.models import Erinnerung, KalenderAbo, KalenderWunsch, Termin

    abo = KalenderAbo.objects.filter(benutzer=benutzer).first()
    termine = Termin.objects.filter(
        Q(angelegt_von=benutzer.get_username()) | Q(kalender__besitzer=benutzer)
    ).select_related("kalender")
    wunsch = KalenderWunsch.objects.filter(benutzer=benutzer).first()
    erinnert = Erinnerung.objects.filter(benutzer=benutzer).select_related("termin")
    if not (abo or termine.exists() or wunsch or erinnert.exists()):
        return
    pdf.ueberschrift("Kalender")
    if abo:
        pdf.absatz(f"Abo-Link angelegt am {abo.angelegt_am:%d.%m.%Y}"
                   + (f", zuletzt abgerufen am {abo.abgerufen_am:%d.%m.%Y}"
                      if abo.abgerufen_am else "") + ".")  # fmt: skip
    if termine.exists():
        pdf.tabelle(["Kalender", "Termin", "Beginn"], [
            [t.kalender.name, t.titel, f"{t.beginn:%d.%m.%Y %H:%M}"] for t in termine
        ], breiten=[0.3, 0.45, 0.25])  # fmt: skip
    if wunsch:
        pdf.absatz("Erinnerungen in bintafeln und aufs Handy: "
                   + ("an." if wunsch.erinnern else "aus."))  # fmt: skip
    if erinnert.exists():
        pdf.tabelle(["Erinnerung an", "Beginn", "Gelesen"], [
            [e.termin.titel, f"{e.beginn:%d.%m.%Y %H:%M}", "ja" if e.gelesen else "nein"]
            for e in erinnert
        ], breiten=[0.5, 0.3, 0.2])  # fmt: skip


def anleitung(request):
    """Teil B der Betriebsanleitung (ADR 0213): welche Zugänge und Kalender abgeglichen werden –
    ohne Benutzername und Passwort."""
    from urllib.parse import urlparse

    from apps.kalender.models import Kalender, Zugang

    zeilen = []
    for z in Zugang.objects.all():
        zeilen.append((f"Zugang {z.anbieter_name}", f"CalDAV bei {urlparse(z.server).hostname}"))
    for k in Kalender.objects.filter(besitzer__isnull=True).select_related("zugang"):
        if k.ist_caldav:
            art = "lesen und schreiben" if k.schreiben else "nur lesen"
            wert = f"über {k.zugang.anbieter_name} ({art})"
            if not k.zeigen:
                wert += ", nicht gezeigt"
        else:
            wert = "nur in bintafeln"
        zeilen.append((f"Kalender „{k.name}“", wert))
    return [("Kalender", zeilen)] if zeilen else []


MODUL = Modul(
    kennung="kalender",
    titel="Kalender",
    beschreibung="Gemeinsame Kalender für Vorstand und Gruppen, auch mit GMX, Nextcloud und "
    "anderen CalDAV-Kalendern; „Mein Kalender“ mit eigenen Einsätzen und privaten Terminen; "
    "Erinnerungen; Schließzeiten und Termine der Warteliste; Export und Abo fürs Handy",
    app_label="kalender",
    pfade=("/kalender/",),
    rechte=(
        ("kalender.mein", "Mein Kalender: eigene Einsätze, private Termine und die für mich "
         "freigegebenen Kalender",
         "Private Termine sieht nur die Person selbst – auch der Admin nicht."),
        ("kalender.sehen", "Kalender sehen (welche, legt die Einrichtung je Rolle fest)", ""),
        ("kalender.verwalten", "Kalender einrichten (auch den CalDAV-Zugang) und alle sehen",
         "Sieht alle Kalender und kann in jeden eintragen."),
    ),
    vorgaben={"Büro": ("kalender.sehen", "kalender.mein"),
              **{r: ("kalender.mein",) for r in ("Aufnahme", "Verteilung", "Fahrer", "Beifahrer",
                                                  "Personalverwaltung", "Beisitzer")}},
    kapitel=(("kalender", "Kalender", ("kalender.sehen", "kalender.verwalten", "kalender.mein")),),
    menue=menue,
    regelmaessig=regelmaessig,
    kopfzeile="kalender/_erinnerung_platz.html",
    sicherung_ausgenommen=("kalender.erinnerung",),
    benachrichtigungen=(Art(
        "kalender_erinnerung", "Erinnerung an Vereinstermine",
        "Termine in Kalendern mit „Erinnerungen auch per Mail“, so lange vorher wie beim Termin "
        "gewählt.",
        fuer=_hat_kalender, offen=_termin_da,
        wann="vor einem Termin mit Erinnerung in einem Kalender mit „Erinnerungen auch per Mail“",
        an="alle, für die der Kalender freigegeben ist",
    ),),
    schnellzugriff=schnellzugriff,
    mein_konto=mein_konto,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    anleitung=anleitung,
)  # fmt: skip
