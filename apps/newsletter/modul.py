"""Beschreibung des Moduls Newsletter für den Modulrahmen (ADR 0049, ADR 0292). Ohne
Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Post und Formulare/Newsletter", [
            ("newsletter.verwalten", eintrag("Empfänger", "newsletter:liste")),
        ]),
    ]  # fmt: skip


def _zeilen(pdf, email: str) -> None:
    from django.utils import timezone

    from apps.newsletter.models import Empfaenger

    e = Empfaenger.objects.filter(email=(email or "").strip().lower()).first() if email else None
    if e is None:
        return
    stand = "angemeldet"
    if not e.angemeldet:
        stand = f"abbestellt am {timezone.localtime(e.abbestellt_am):%d.%m.%Y}"
    pdf.ueberschrift("Newsletter")
    pdf.tabelle(
        ["E-Mail-Adresse", "In der Liste seit", "Stand", "Gruppen"],
        [[e.email, f"{timezone.localtime(e.angelegt_am):%d.%m.%Y}", stand,
          ", ".join(e.gruppen) or "–"]],
        breiten=[0.35, 0.17, 0.23, 0.25],
    )  # fmt: skip


def auskunft_haushalt(haushalt, pdf):
    _zeilen(pdf, haushalt.email)


def auskunft_adresse(adresse, pdf):
    _zeilen(pdf, adresse.mail)


def auskunft_mitarbeiter(benutzer, pdf):
    _zeilen(pdf, benutzer.email)


MODUL = Modul(
    kennung="newsletter",
    titel="Newsletter",
    beschreibung="Eigene Liste von E-Mail-Adressen für einen Newsletter (Kunden, Spender, "
    "Mitglieder, Ehrenamtliche), mit Abbestellen über einen Link",
    app_label="newsletter",
    pfade=("/newsletter/",),
    rechte=(
        ("newsletter.verwalten", "Newsletter: Empfängerliste sehen, einlesen und pflegen",
         "Alle E-Mail-Adressen der Liste, auch die der Kunden."),
    ),
    kapitel=(("newsletter", "Newsletter", ("newsletter.verwalten",)),),
    menue=menue,
    sicherung_bereich="adressen",
    auskunft_haushalt=auskunft_haushalt,
    auskunft_adresse=auskunft_adresse,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
)  # fmt: skip
