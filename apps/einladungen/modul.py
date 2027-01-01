"""Beschreibung des Moduls Einladungen für den Modulrahmen (ADR 0049, ADR 0298). Ohne
Datenbankzugriff."""

from apps.core.mailuebersicht import Mail
from apps.core.module import Aushangseite, Modul


def menue(eintrag):
    return [
        ("Post und Formulare", [
            ("einladungen.verwalten", eintrag("Einladungen mit Zu- und Absage",
                                              "einladungen:liste")),
        ]),
    ]  # fmt: skip


def _zeilen(pdf, gaeste) -> None:
    from django.utils import timezone

    zeilen = []
    for g in gaeste.select_related("einladung").distinct():
        antwort = g.get_antwort_display()
        if g.begleitung:
            antwort += f", dazu {g.begleitung}"
        am = f"{timezone.localtime(g.geantwortet_am):%d.%m.%Y}" if g.geantwortet_am else "–"
        zeilen.append([str(g.einladung), g.email or "–", antwort, am, g.nachricht or "–"])
    if not zeilen:
        return
    pdf.ueberschrift("Einladungen")
    pdf.tabelle(["Einladung", "E-Mail", "Antwort", "Am", "Nachricht"], zeilen,
                breiten=[0.28, 0.22, 0.17, 0.11, 0.22])  # fmt: skip


def auskunft_haushalt(haushalt, pdf):
    from apps.einladungen.models import Gast

    _zeilen(pdf, Gast.objects.filter(kundennummer=haushalt.kundennummer))


def auskunft_adresse(adresse, pdf):
    from apps.einladungen.models import Gast

    _zeilen(pdf, Gast.objects.filter(adresse=adresse))


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.einladungen.models import Gast

    _zeilen(pdf, Gast.objects.filter(adresse__konto=benutzer))


def regelmaessig():
    from apps.einladungen import versand

    return versand.faellige_senden()


def fristen():
    from apps.einladungen import gaeste

    gaeste.fristen_anwenden()


def _folien(wert, von, bis):
    from apps.einladungen import aushang

    return aushang.folien(wert, von, bis)


def _platz(teil):
    from apps.einladungen import aushang

    return aushang.platz(teil)


def _aendern(teil, daten, person, von, basis):
    from apps.einladungen import aushang

    return aushang.aendern(teil, daten, person, von, basis)


def aushang():
    return [Aushangseite(kennung="einladungen", titel="Einladungen: wer kommt, wer nicht",
                         recht="einladungen.verwalten", auswahl=list, folien=_folien,
                         platz=_platz, aendern=_aendern)]  # fmt: skip


MODUL = Modul(
    kennung="einladungen",
    titel="Einladungen mit Zu- und Absage",
    beschreibung="Zu einer Veranstaltung per E-Mail einladen; die Gäste sagen über den Link in der "
    "Mail zu oder ab, und eine Liste zeigt, wer kommt – auf Wunsch auch auf dem Aushang-Monitor",
    app_label="einladungen",
    pfade=("/einladungen/",),
    rechte=(
        ("einladungen.verwalten", "Einladungen: schreiben, senden und Antworten sehen",
         "Zu Veranstaltungen einladen und die Gästeliste mit Namen, E-Mail-Adressen und "
         "Antworten sehen. Kunden als Gäste wählt nur, wer auch Serienbriefe an Kunden "
         "schreiben darf."),
    ),
    kapitel=(("einladungen", "Einladungen mit Zu- und Absage", ("einladungen.verwalten",)),),
    menue=menue,
    sicherung_bereich="adressen",
    regelmaessig=regelmaessig,
    fristen=fristen,
    aushang=aushang,
    mails=(
        Mail("Einladung mit Zu- und Absage",
             "Wenn jemand unter „Post und Formulare → Einladungen mit Zu- und Absage“ eine "
             "Einladung oder eine Erinnerung abschickt. Verschickt wird in Portionen, damit die "
             "Grenze des Mail-Anbieters hält.",
             "Die Gäste der Einladung mit E-Mail-Adresse; eine Erinnerung nur, wer noch nicht "
             "geantwortet hat.",
             ("Einladungen mit Zu- und Absage", "einladungen:liste", "einladungen.verwalten")),
    ),
    auskunft_haushalt=auskunft_haushalt,
    auskunft_adresse=auskunft_adresse,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
)  # fmt: skip
