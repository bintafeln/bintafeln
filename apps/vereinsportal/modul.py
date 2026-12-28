"""Beschreibung des Moduls für den Modulrahmen (ADR 0049, ADR 0126). Ohne Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Finanzen/Spenden", [
            # Ein Eintrag für beides: von Hand hochladen und automatisch abrufen. Er steht für
            # beide Rechte da (dieselbe Adresse erscheint im Menü nur einmal).
            ("vereinsportal.nutzen", eintrag("Aus WISO MeinVerein einlesen",
                                             "vereinsportal:start")),
            ("vereinsportal.abruf", eintrag("Aus WISO MeinVerein einlesen",
                                            "vereinsportal:start")),
        ]),
        ("Einstellungen/Finanzen", [
            ("vereinsportal.nutzen", eintrag("WISO MeinVerein", "vereinsportal:einstellungen")),
        ]),
    ]  # fmt: skip


def datenimport(request):
    """Die Kontaktliste steht auch auf der Seite „Daten importieren“."""
    from django.urls import reverse

    from apps.konten import rollen

    if not (rollen.hat_recht(request.user, "vereinsportal.nutzen")
            and rollen.hat_recht(request.user, "adressen.importieren")):  # fmt: skip
        return []
    return [{"titel": "Kontakte aus WISO MeinVerein",
             "url": reverse("vereinsportal:start") + "#kontaktliste-form",
             "beschreibung": "Die Kontaktliste (Excel „Kontakte“) mit Anschrift, Bankverbindung, "
             "Lastschriftmandat und Spenden-Abo ins Adressbuch abgleichen."}]  # fmt: skip


def mein_konto(request):
    """Kachel auf „Mein Konto“: die eigenen Zugangsdaten – nur dort werden sie eingetragen,
    geändert und gelöscht."""
    from django.template.loader import render_to_string

    from apps.konten import rollen
    from apps.vereinsportal.models import Zugang

    if not rollen.hat_recht(request.user, "vereinsportal.abruf"):
        return ""
    zugang = Zugang.objects.filter(benutzer=request.user).first()
    return render_to_string("vereinsportal/_mein_konto.html", {"zugang": zugang},
                            request=request)  # fmt: skip


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.vereinsportal.models import Abruf, Zugang

    zugang = Zugang.objects.filter(benutzer=benutzer).first()
    abrufe = Abruf.objects.filter(benutzer=benutzer)
    if not zugang and not abrufe.exists():
        return
    pdf.ueberschrift("WISO MeinVerein")
    if zugang:
        pdf.absatz(f"Gespeicherte Zugangsdaten: E-Mail {zugang.email}, Passwort verschlüsselt "
                   f"gespeichert (geändert am {zugang.geaendert_am:%d.%m.%Y}).")  # fmt: skip
    if abrufe.exists():
        pdf.tabelle(["Gestartet am", "Zeitraum", "Ergebnis"],
                    [[f"{a.gestartet_am:%d.%m.%Y %H:%M}", f"{a.von:%d.%m.%Y} – {a.bis:%d.%m.%Y}",
                      a.get_stand_display()] for a in abrufe],
                    breiten=[0.3, 0.4, 0.3])  # fmt: skip


MODUL = Modul(
    kennung="vereinsportal",
    fremdbelege=True,
    titel="Spendenbelege aus WISO MeinVerein",
    beschreibung="Für Tafeln, die ihre Spendenbescheinigungen in WISO MeinVerein ausstellen: "
    "Finanzexport und die Liste der Spender mit E-Mail einlesen (von Hand oder automatisch). Die "
    "Spenden kommen in die Spendenliste, die Spender ins Adressbuch; bintafeln stellt für sie "
    "keine zweite Bestätigung aus, erstellt aber Sammelbestätigungen für Mehrfachspender.",
    app_label="vereinsportal",
    pfade=("/vereinsportal/",),
    rechte=(
        ("vereinsportal.nutzen", "Spenden aus WISO MeinVerein einlesen",
         "Finanzexport und Spenderliste von Hand einlesen und die Einstellungen dazu ändern. "
         "Dabei entstehen Spenden und Adressen."),
        ("vereinsportal.abruf", "Automatischer Abruf mit eigenen Zugangsdaten",
         "Finanzexport und Spenderliste automatisch aus WISO MeinVerein holen. Jedes Konto "
         "trägt dafür seine eigenen Zugangsdaten ein; andere sehen und nutzen sie nicht. "
         "Gedacht für Vorstand und Admin."),
    ),
    vorgaben={"Büro": ("vereinsportal.nutzen",)},
    hilfe_teil="Finanzen",
    kapitel=(("vereinsportal", "Spendenbelege aus WISO MeinVerein",
              ("vereinsportal.nutzen",)),),
    menue=menue,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    mein_konto=mein_konto,
    datenimport=datenimport,
    sicherung_bereich="adressen",
)  # fmt: skip
