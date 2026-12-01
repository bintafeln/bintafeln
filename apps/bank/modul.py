"""Beschreibung des Moduls für den Modulrahmen (ADR 0049, ADR 0187). Ohne Datenbankzugriff."""

from apps.core.benachrichtigung import Art
from apps.core.module import Modul


def menue(eintrag):
    return [
        # Eigener Abschnitt neben „Spenden“: Konten und Buchungen sind mehr als Spenden
        ("Verein/Finanzen", [
            ("bank.umsaetze", eintrag("Kontoumsätze", "bank:umsaetze")),
        ]),
        ("Einstellungen/Verein", [
            ("bank.umsaetze", eintrag("Kontoumsätze", "bank:einstellungen")),
            ("bank.umsaetze", eintrag("Kategorien der Kontoumsätze", "bank:kategorien")),
        ]),
    ]  # fmt: skip


def mein_konto(request):
    """Kachel auf „Mein Konto“: die eigenen Bankzugänge – nur dort werden sie eingetragen,
    geändert und gelöscht."""
    from django.template.loader import render_to_string

    from apps.bank.models import Bankzugang
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "bank.zugang"):
        return ""
    zugaenge = Bankzugang.objects.filter(benutzer=request.user)
    return render_to_string("bank/_mein_konto.html", {"zugaenge": zugaenge}, request=request)


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.bank.models import Abruf, Bankzugang

    zugaenge = Bankzugang.objects.filter(benutzer=benutzer)
    abrufe = Abruf.objects.filter(zugang__benutzer=benutzer)
    if not zugaenge.exists():
        return
    pdf.ueberschrift("Bankzugang für Kontoumsätze")
    for z in zugaenge:
        if z.paypal:
            zugang = (f"{z.name}: PayPal, API-Benutzername {z.anmeldename}, Schlüssel zu den "
                      "API-Zugangsdaten verschlüsselt gespeichert, ")  # fmt: skip
        else:
            pin = "PIN verschlüsselt gespeichert" if z.pin_gespeichert else "PIN nicht gespeichert"
            zugang = f"{z.name}: Bankleitzahl {z.blz}, Anmeldename {z.anmeldename}, {pin}, "
        pdf.absatz(
            zugang + f"{'Abruf jede Nacht' if z.naechtlich else 'Abruf von Hand'}, "
            f"{z.konten.count()} Konto/Konten für den Abruf gewählt "
            f"(geändert am {z.geaendert_am:%d.%m.%Y})."
        )
    if abrufe.exists():
        pdf.tabelle(["Gestartet am", "Zugang", "Ergebnis"],
                    [[f"{a.gestartet_am:%d.%m.%Y %H:%M}", a.zugang_name, a.get_stand_display()]
                     for a in abrufe],
                    breiten=[0.3, 0.4, 0.3])  # fmt: skip


def fristen():
    from apps.bank import ablauf

    ablauf.fristen()


def _hat_zugang(benutzer) -> bool:
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, "bank.zugang")


MODUL = Modul(
    kennung="bank",
    titel="Kontoumsätze",
    beschreibung="Holt die Umsätze der Konten der Tafel bei der Bank ab – von Hand oder jede "
    "Nacht –, damit Spenden daraus übernommen werden können. Jede Person richtet dafür ihren "
    "eigenen Online-Banking-Zugang ein und wählt die Konten; andere sehen und nutzen ihn nicht. "
    "Braucht den zusätzlichen Dienst „bank“ auf dem Server.",
    app_label="bank",
    pfade=("/bank/",),
    rechte=(
        ("bank.umsaetze", "Kontoumsätze sehen und bearbeiten",
         "Die abgeholten Umsätze der gewählten Konten sehen, als erledigt übergehen und die "
         "Einstellungen dazu ändern. In den Umsätzen stehen Namen und Verwendungszwecke."),
        ("bank.zugang", "Eigenen Bankzugang einrichten und abrufen",
         "Den eigenen Online-Banking-Zugang eintragen, Konten wählen und Umsätze abrufen. Jedes "
         "Konto sieht und nutzt nur seinen eigenen Zugang. Gedacht für Vorstand und Kasse."),
    ),
    kapitel=(("bank", "Kontoumsätze", ("bank.umsaetze", "bank.zugang")),),
    menue=menue,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    mein_konto=mein_konto,
    fristen=fristen,
    sicherung_bereich="adressen",
    benachrichtigungen=(
        Art("bank_freigabe", "Kontoumsätze: neue Freigabe in der Banking-App nötig",
            "Der automatische Abruf ruht, bis Sie den Abruf einmal selbst starten und freigeben.",
            fuer=_hat_zugang, nie_erlaubt=False,
            wann="Wenn die Bank beim automatischen Abruf eine neue Freigabe verlangt.",
            an="die Person, der der Bankzugang gehört"),
    ),
)  # fmt: skip
