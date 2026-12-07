"""Beschreibung des Moduls Kalender für den Modulrahmen (ADR 0049, ADR 0250). Ohne
Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Kalender", [
            ("kalender.sehen", eintrag("Kalender", "kalender:start", genau=True)),
            ("kalender.verwalten", eintrag("Kalender", "kalender:start", genau=True)),
            ("kalender.sehen", eintrag("Termin eintragen", "kalender:termin_neu")),
        ]),
        ("Einstellungen/Kalender", [
            ("kalender.verwalten", eintrag("Kalender einrichten", "kalender:einrichten")),
        ]),
    ]  # fmt: skip


def schnellzugriff(request):
    """Knopf „Mein Kalender“ im Schnellzugriff der Startseite."""
    from django.urls import reverse

    from apps.core.module import Knopf
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "kalender.sehen", "kalender.verwalten"):
        return []
    return [Knopf("📅 Mein Kalender", reverse("kalender:start"), "start-kalender")]


def regelmaessig():
    from apps.kalender import abgleich

    abgleich.regelmaessig()


def mein_konto(request):
    """Kachel auf „Mein Konto“: der persönliche Abo-Link fürs Handy oder Outlook."""
    from django.template.loader import render_to_string

    from apps.kalender.models import KalenderAbo
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "kalender.sehen", "kalender.verwalten"):
        return ""
    return render_to_string("kalender/_mein_konto.html", {
        "abo": KalenderAbo.objects.filter(benutzer=request.user).first(),
        "link": request.session.pop("kalender_abo_link", ""),
    }, request=request)  # fmt: skip


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.kalender.models import KalenderAbo, Termin

    abo = KalenderAbo.objects.filter(benutzer=benutzer).first()
    termine = Termin.objects.filter(angelegt_von=benutzer.get_username()).select_related("kalender")
    if not abo and not termine.exists():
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


def anleitung(request):
    """Teil B der Betriebsanleitung (ADR 0213): welche Zugänge und Kalender abgeglichen werden –
    ohne Benutzername und Passwort."""
    from urllib.parse import urlparse

    from apps.kalender.models import Kalender, Zugang

    zeilen = []
    for z in Zugang.objects.all():
        zeilen.append((f"Zugang {z.anbieter_name}", f"CalDAV bei {urlparse(z.server).hostname}"))
    for k in Kalender.objects.select_related("zugang"):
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
    "anderen CalDAV-Kalendern; Schließzeiten und Termine der Warteliste; Export und Abo fürs Handy",
    app_label="kalender",
    pfade=("/kalender/",),
    rechte=(
        ("kalender.sehen", "Kalender sehen (welche, legt die Einrichtung je Rolle fest)", ""),
        ("kalender.verwalten", "Kalender einrichten (auch den CalDAV-Zugang) und alle sehen",
         "Sieht alle Kalender und kann in jeden eintragen."),
    ),
    vorgaben={"Büro": ("kalender.sehen",)},
    kapitel=(("kalender", "Kalender", ("kalender.sehen", "kalender.verwalten")),),
    menue=menue,
    regelmaessig=regelmaessig,
    schnellzugriff=schnellzugriff,
    mein_konto=mein_konto,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    anleitung=anleitung,
)  # fmt: skip
