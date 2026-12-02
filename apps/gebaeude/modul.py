"""Beschreibung des Moduls Gebäude für den Modulrahmen (ADR 0049, ADR 0212). Ohne
Datenbankzugriff."""

from apps.core.module import Modul


def menue(eintrag):
    return [
        ("Gebäude", [
            # ein Eintrag für beide Rechte (dieselbe Adresse erscheint im Menü nur einmal)
            ("gebaeude.sehen", eintrag("Heizung, Fenster, Licht", "gebaeude:uebersicht")),
            ("gebaeude.fenster", eintrag("Heizung, Fenster, Licht", "gebaeude:uebersicht")),
        ]),
        ("Einstellungen/Gebäude", [
            ("gebaeude.einrichten", eintrag("Home Assistant und Geräte", "gebaeude:einrichten")),
        ]),
    ]  # fmt: skip


def startseite(request):
    """Offene Fenster und Türen auf der Startseite – für alle, die sie sehen dürfen."""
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


MODUL = Modul(
    kennung="gebaeude",
    titel="Gebäude",
    beschreibung="Heizung, Fenster, Licht und Stromverbrauch aus Home Assistant auf einer Seite: "
    "ansehen, schalten und sehen, was offen steht",
    app_label="gebaeude",
    pfade=("/gebaeude/",),
    rechte=(
        (
            "gebaeude.fenster",
            "Offene Fenster und Türen sehen",
            "Zeigt auf der Seite und auf der Startseite, welche Fenster und Türen offen stehen – "
            "z. B. für alle, die abends als Letzte gehen.",
        ),
        (
            "gebaeude.sehen",
            "Heizung, Licht und Stromverbrauch sehen",
            "Die ganze Seite mit allen freigegebenen Geräten und Werten.",
        ),
        (
            "gebaeude.schalten",
            "Heizung und Licht schalten",
            "Heizung wärmer, kälter, an und aus; Licht und Schalter an und aus. Jeder "
            "Schaltvorgang steht mit Namen im Änderungsprotokoll. Zusätzlich zum Sehen.",
        ),
        (
            "gebaeude.einrichten",
            "Home Assistant verbinden und Geräte einrichten",
            "Schlüssel erzeugen und sperren, Geräte benennen, zeigen und zum Schalten freigeben.",
        ),
    ),
    kapitel=(
        (
            "gebaeude",
            "Gebäude: Heizung, Fenster, Licht (Home Assistant)",
            ("gebaeude.fenster", "gebaeude.sehen", "gebaeude.einrichten"),
        ),
    ),  # fmt: skip
    menue=menue,
    startseite=startseite,
    fristen=fristen,
    sicherung_ausgenommen=("gebaeude.auftrag",),
)
