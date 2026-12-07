"""Beschreibung des Moduls Anrufbeantworter für den Modulrahmen (ADR 0049, ADR 0261). Ohne
Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Post", [
            ("anrufbeantworter.hoeren", eintrag("Anrufbeantworter", "anrufbeantworter:liste")),
        ]),
        ("Einstellungen/Post", [
            ("anrufbeantworter.einrichten",
             eintrag("Anrufbeantworter einrichten", "anrufbeantworter:einrichten")),
        ]),
    ]  # fmt: skip


def fristen():
    from apps.anrufbeantworter import ablauf

    ablauf.fristen()


def anleitung(request):
    """Teil B der Betriebsanleitung: Stand der Verbindung – nie der Schlüssel (ADR 0213)."""
    from django.utils import timezone

    from apps.anrufbeantworter import ablauf
    from apps.anrufbeantworter.models import AnrufbeantworterEinstellungen

    e = AnrufbeantworterEinstellungen.laden()
    stand = {None: "hat sich noch nie gemeldet", True: "verbunden",
             False: "meldet sich zurzeit nicht"}[ablauf.verbunden()]  # fmt: skip
    if e.letzter_kontakt:
        kontakt = timezone.localtime(e.letzter_kontakt)
        stand += f"; letzte Meldung am {kontakt:%d.%m.%Y} um {kontakt:%H:%M} Uhr"
    return [("Anrufbeantworter (über Home Assistant)", [
        ("Verbindung", stand),
        ("Schlüssel", "vorhanden (steht nur in Home Assistant)" if e.schluessel_hash
         else "keiner"),
        ("Aufbewahrung", f"{e.aufbewahrung_tage} Tage"),
    ])]  # fmt: skip


MODUL = Modul(
    kennung="anrufbeantworter",
    titel="Anrufbeantworter",
    beschreibung="Nachrichten vom Anrufbeantworter der Fritzbox über Home Assistant: anhören, "
    "als abgehört markieren, nach einer Frist automatisch löschen",
    app_label="anrufbeantworter",
    pfade=("/anrufbeantworter/",),
    rechte=(
        (
            "anrufbeantworter.hoeren",
            "Anrufbeantworter abhören",
            "Die Nachrichten mit Rufnummer und Aufnahme anhören und als abgehört markieren.",
        ),
        (
            "anrufbeantworter.loeschen",
            "Nachrichten auf dem Anrufbeantworter löschen",
            "Einzelne Nachrichten in den Papierkorb legen. Zunächst nur für den Admin.",
        ),
        (
            "anrufbeantworter.einrichten",
            "Anrufbeantworter einrichten",
            "Schlüssel für Home Assistant erzeugen und sperren, Aufbewahrung der Nachrichten "
            "einstellen.",
        ),
    ),
    kapitel=(
        (
            "anrufbeantworter",
            "Anrufbeantworter der Fritzbox",
            ("anrufbeantworter.hoeren", "anrufbeantworter.loeschen", "anrufbeantworter.einrichten"),
        ),
    ),
    menue=menue,
    fristen=fristen,
    anleitung=anleitung,
)
