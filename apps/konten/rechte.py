"""Rechte von bintafeln (ADR 0033).

Jede Rolle (Django-Gruppe mit ``konten.Rolle``) bekommt eine Auswahl dieser Rechte. Ansichten
prüfen nur noch Rechte, nie Rollennamen. Die Rolle Admin hat immer alle Rechte.

Neue Rechte hier ergänzen: Code, Bereich, Bezeichnung; dazu in ``VORGABEN`` festlegen, welche
mitgelieferte Rolle es bekommt (gilt nur beim ersten Anlegen der Rolle; bestehende Rollen
erhalten neue Rechte über eine Datenmigration).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Recht:
    code: str
    bereich: str
    bezeichnung: str
    hilfe: str = ""


EINLASS = "Einlass und Kasse"
KUNDEN = "Kunden"
ANTRAEGE = "Anträge"
STATISTIK = "Statistik und Daten"
TEAM = "Team (Ehrenamtliche und Angestellte)"
ADRESSEN = "Adressen und Verein"
FINANZEN = "Finanzen"
POST = "Post und Formulare"
EINSTELLUNGEN = "Einstellungen"

KATALOG = [
    # Einlass und Kasse
    Recht("einlass.nutzen", EINLASS, "Einlass öffnen und Kunden aufrufen (Ampel)"),
    Recht("einlass.abholung", EINLASS, "Abholungen buchen"),
    Recht("einlass.zahlung", EINLASS, "Zahlungen ohne Abholung buchen"),
    Recht("einlass.ausnahme", EINLASS, "Ausnahme für heute erteilen"),
    Recht("einlass.sonderaktion", EINLASS, "Teilnahme an Sonderaktionen eintragen"),
    Recht("einlass.nachtragen", EINLASS, "Abholungen von heute und gestern nachtragen",
          "Kunden, die da waren, aber nicht eingetragen werden konnten (z. B. Papierliste); nur "
          "an den eigenen Ausgabestellen und nur, wenn die Ampel nicht Rot gezeigt hätte."),
    Recht("einlass.nachtragen_alle", EINLASS, "Abholungen ohne Zeitgrenze und trotz Rot nachtragen",
          "Jeder vergangene Tag; auch Kunden, bei denen die Ampel Rot gezeigt hätte."),
    Recht("einlass.zuruecknehmen", EINLASS,
          "Abholungen, Zahlungen und Sonderaktionen selbst zurücknehmen",
          "Auch an späteren Tagen. Ohne dieses Recht geht am Einlass nur ein Korrekturwunsch."),
    Recht("korrekturen.entscheiden", EINLASS, "Korrekturwünsche vom Einlass entscheiden",
          "Wer dieses Recht hat, bekommt neue Korrekturwünsche per Mail."),
    Recht("kasse.sehen", EINLASS, "Kasse und Kassenbericht ansehen"),
    Recht("kasse.einzelbuchungen", EINLASS, "In der Kasse Einzelbuchungen mit Kundennummer sehen"),
    Recht("konto.korrektur", EINLASS, "Kundenkonto korrigieren"),
    Recht("konto.buchung_aendern", EINLASS, "Einzelne Buchungen im Kundenkonto ändern und löschen",
          "Jede Buchung, auch von früheren Tagen; der Kontostand zieht nach. Die Änderung steht "
          "im Änderungsprotokoll."),
    Recht("sonderaktionen.verwalten", EINLASS, "Sonderaktionen anlegen, ändern und auswerten"),
    # Kunden
    Recht("kunden.liste", KUNDEN, "Kundenliste und Suche"),
    Recht("kunden.exportieren", KUNDEN, "Kundenliste als CSV-Datei exportieren",
          "Nur die eigenen Ausgabestellen; Spalten unter „Kunden → Einstellungen → Kundenstamm "
          "und Zusatzfelder“. Jeder Export steht im Zugriffsprotokoll."),
    Recht("kunden.alle_ausgabestellen", KUNDEN, "Kunden aller Ausgabestellen aufrufen",
          "Ohne dieses Recht sieht, wer einer Ausgabestelle zugeordnet ist, nur deren Kunden."),
    Recht("kunden.ansehen", KUNDEN, "Seite eines Haushalts ansehen (Grundangaben)",
          "Kundennummer, Personen, Haushaltsgröße, Ausgabestelle, Ausweis, aktive Sperren, "
          "letzte Abholungen, Notizen"),
    Recht("kunden.stammdaten", KUNDEN, "Status, Kunde seit, Einkommensart, Staatsangehörigkeit, "
          "Familienstand sehen"),
    Recht("kunden.kontakt", KUNDEN, "Anschrift, Telefon und E-Mail sehen"),
    Recht("kunden.besondere_kategorie", KUNDEN, "Angaben der besonderen Kategorie (Art. 9) sehen"),
    Recht("kunden.sperren_alle", KUNDEN, "Alle Sperren und Ausnahmen sehen (auch vergangene)"),
    Recht("kunden.abholungen_alle", KUNDEN, "Alle Abholungen mit Beitrag und Erfasser sehen"),
    Recht("kunden.konto", KUNDEN, "Kundenkonto und Buchungen sehen"),
    Recht("kunden.anmerkungen", KUNDEN, "Interne Anmerkungen sehen"),
    Recht("kunden.notizen", KUNDEN, "Notizen schreiben und eigene löschen"),
    Recht("kunden.herausnehmen", KUNDEN, "Kunden herausnehmen und sperren",
          "Wer lange nicht gekommen ist, lässt sich mit einem Knopf auf der Kundenseite "
          "herausnehmen: Der Ausweis endet, der Kunde wird für die eingestellte Zeit gesperrt. "
          "Vorgabe: nur Admin."),
    Recht("kunden.wechsel_entscheiden", KUNDEN, "Wechselwünsche der Kunden entscheiden",
          "Möchte ein Kunde Uhrzeit, Tag oder Ausgabestelle wechseln, trägt der Einlass das ein. "
          "Mit diesem Recht genehmigt oder lehnt man ab – gedacht für den Vorstand. "
          "Vorgabe: nur Admin."),
    Recht("kunden.notizen_loeschen", KUNDEN, "Alle Notizen löschen"),
    Recht("kunden.nachrichten", KUNDEN, "Nachrichten der Ausgabestellen zu Kunden lesen",
          "Ausgabestellen schreiben sie zu Kunden, die sie nicht aufrufen dürfen."),
    Recht("kunden.dokumente", KUNDEN, "Dokumente ansehen"),
    Recht("kunden.dokumente_verwalten", KUNDEN, "Dokumente hochladen und löschen"),
    Recht("kunden.dokument_foto", KUNDEN, "Foto eines Nachweises aufnehmen",
          "Am Einlass und beim Haushalt: Bescheid oder Behindertenausweis fotografieren und "
          "beim Haushalt ablegen (auch mehrere Seiten). Ansehen darf die Fotos nur, wer „Dokumente "
          "ansehen“ hat."),
    Recht("kunden.historie", KUNDEN, "Historie sehen"),
    Recht("kunden.ausweis", KUNDEN, "Kundenausweise drucken"),
    Recht("kunden.auskunft", KUNDEN, "Auskunft nach Art. 15 erstellen"),
    Recht("kunden.importieren", KUNDEN, "Kundenstamm importieren"),
    Recht("kunden.bearbeiten", KUNDEN, "Haushalte anlegen und bearbeiten"),
    Recht("kunden.nummer_aendern", KUNDEN, "Kundennummer vergeben und ändern",
          "Sonst vergibt bintafeln die nächste freie Nummer; Vorgabe nur Admin."),
    Recht("kunden.loeschen", KUNDEN, "Haushalte löschen"),
    Recht("kunden.zugriffsprotokoll", KUNDEN, "Zugriffsprotokoll ansehen"),
    # Anträge
    Recht("antraege.sehen", ANTRAEGE, "Anträge, Anhänge und Auskunft ansehen, CSV-Export"),
    Recht("antraege.bearbeiten", ANTRAEGE, "Anträge bearbeiten, Status, Anmerkungen, Papierkorb"),
    Recht("antraege.aufnehmen", ANTRAEGE, "Anträge in den Kundenstamm aufnehmen"),
    Recht("antraege.loeschen", ANTRAEGE, "Anträge endgültig löschen"),
    Recht("antraege.nachweise_viele", ANTRAEGE,
          "Mehr Nachweise je Antrag hochladen (bis 30 statt 5)"),  # fmt: skip
    # Statistik und Daten
    Recht("statistik.sehen", STATISTIK, "Statistik ansehen und als CSV herunterladen",
          "Nur Summen, keine Personendaten. Wer einer Ausgabestelle zugeordnet ist, sieht nur "
          "deren Zahlen."),
    Recht("daten.exportieren", STATISTIK, "Alle Daten exportieren (Datensicherung)",
          "Die Datei enthält sämtliche Personendaten, verschlüsselt mit einem Passwort."),
    Recht("daten.importieren", STATISTIK, "Daten aus einer Exportdatei zurücklesen",
          "Kann Daten überschreiben; „Vollständig ersetzen“ löscht alles andere."),
    # Mitarbeitende und Personal
    Recht("mitarbeitende.verwalten", TEAM, "Mitarbeitende anlegen, bearbeiten, sperren",
          "Rollen vergeben kann man nur, wenn man selbst alle Rechte der Rolle hat; "
          "Admin-Konten bearbeitet nur ein Admin."),
    Recht("mitarbeitende.nummer", TEAM, "Mitarbeiternummer von Hand vergeben",
          "Die Personalnummer sonst automatisch; mit diesem Recht kann man sie im Profil selbst "
          "setzen. Vorgabe: nur Admin."),
    Recht("mitarbeitende.loeschen", TEAM, "Gesperrte Mitarbeitende endgültig löschen",
          "Ein gesperrtes (archiviertes) Konto samt Stammdaten und verknüpfter Adresse in den "
          "Papierkorb legen (wiederherstellbar). Spenden oder Mitgliedschaft verhindern das. "
          "Vorgabe: nur Admin."),
    Recht("mitarbeitende.geburtstage", TEAM, "Geburtstage der Mitarbeitenden sehen",
          "Geburtstagskalender des Teams und – wenn die Tafel es einschaltet – die nächsten "
          "Geburtstage auf der Startseite."),
    Recht("mitarbeitende.geburtstagsbrief", TEAM, "Geburtstagsbrief zu allen Mitarbeitenden",
          "Auf der Startseite geht ein Brief auf, wenn jemand aus dem Team heute oder gestern "
          "Geburtstag hatte – gedacht für den Vorstand. Den eigenen Glückwunsch bekommt jede "
          "Person auch ohne dieses Recht. Vorgabe: nur Admin."),
    Recht("arbeitszeit.geraet", TEAM, "Eigenes Gerät als Arbeitsplatz merken",
          "Unter „Mein Konto“ das eigene Gerät merken lassen: Wer dort angemeldet eine Seite "
          "aufruft, gilt als bei der Arbeit und wird automatisch eingestempelt – auch von "
          "zu Hause (ADR 0231). Vorgabe: nur Admin."),
    Recht("personal.sehen", TEAM, "Personal: Verträge, Abwesenheiten, Stunden, Arbeitszeiten, "
          "vertrauliche Dokumente"),
    # Adressen und Verein (Modul 5)
    Recht("adressen.sehen", ADRESSEN, "Adressbuch ansehen, Adressen exportieren und Auskunft"),
    Recht("adressen.bearbeiten", ADRESSEN, "Adressen anlegen und bearbeiten"),
    Recht("adressen.loeschen", ADRESSEN, "Adressen löschen"),
    Recht("adressen.importieren", ADRESSEN, "Adressen aus einer CSV-Datei importieren"),
    Recht("adressen.bankdaten", ADRESSEN,
          "Bankverbindung, Lastschriftmandat und Spenden-Abo einer Adresse sehen und ändern"),
    Recht("mitglieder.sehen", ADRESSEN, "Mitglieder und Beiträge ansehen und exportieren"),
    Recht("mitglieder.bearbeiten", ADRESSEN, "Mitglieder anlegen, bearbeiten und löschen"),
    Recht("serienbriefe.erstellen", ADRESSEN, "Serienbriefe und -mails an Adressen, Mitglieder "
          "und Spender", "Vorlagen pflegen, Empfänger wählen, PDF erzeugen, E-Mails senden."),
    Recht("serienbriefe.kunden", ADRESSEN, "Serienbriefe auch an Kunden",
          "Zusätzlich zu „Serienbriefe …“; Kunden aus den eigenen Ausgabestellen."),
    # Post und Formulare (ADR 0267)
    Recht("formulare.drucken", POST, "Formulare ausdrucken",
          "Vordrucke unter „Post und Formulare → Formulare“, z. B. „Karte vergessen“. Einzelne "
          "Formulare können zusätzlich ein eigenes Recht verlangen."),
    Recht("formulare.verwalten", POST, "Formulare hochladen und pflegen",
          "Eigene Vordrucke (z. B. Aufnahmeantrag, Fahrtenbuch) unter „Post und Formulare → "
          "Formulare“ hochladen, ändern, ersetzen und löschen; festlegen, wer sie herunterladen "
          "darf."),
    # Finanzen: Spenden (Konten und Buchungen bringt das Modul „Kontoumsätze“ mit)
    Recht("spenden.sehen", FINANZEN, "Spenden ansehen und exportieren"),
    Recht("spenden.erfassen", FINANZEN, "Spenden erfassen, ändern und löschen",
          "Bestätigte Spenden erst nach Storno der Bestätigung."),
    Recht("spenden.bestaetigen", FINANZEN, "Zuwendungsbestätigungen ausstellen und stornieren"),
    # Einstellungen
    Recht("einstellungen.tafel", EINSTELLUNGEN, "Tafel (Name, Farbe, Anschrift, Anmeldung)"),
    Recht("einstellungen.mail", EINSTELLUNGEN, "E-Mail-Versand"),
    Recht("einstellungen.kundenstamm", EINSTELLUNGEN, "Kundenstamm und Zusatzfelder"),
    Recht("einstellungen.listen", EINSTELLUNGEN, "Kundengruppen, Ausgabestellen, Einkommensarten, "
          "Notiz-Vorlagen, Dokumentarten, beitragsfreie Zeiträume, zusätzliche Ausgaben"),
    Recht("einstellungen.schliesszeiten", EINSTELLUNGEN, "Schließzeiten der Ausgabestellen",
          "Zeiträume, in denen eine Ausgabestelle geschlossen hat, anlegen, ändern und löschen "
          "(ADR 0238)."),
    Recht("einstellungen.ausweis", EINSTELLUNGEN, "Kundenausweis gestalten"),
    Recht("einstellungen.ausgabe", EINSTELLUNGEN, "Ausgabe, Ampel und Beiträge"),
    Recht("einstellungen.statistik", EINSTELLUNGEN, "Statistik: Diagramme wählen"),
    Recht("einstellungen.antraege", EINSTELLUNGEN, "Antragsformular und Texte"),
    Recht("einstellungen.personal", EINSTELLUNGEN, "Mitarbeitende und Dokumentkategorien"),
    Recht("einstellungen.arbeitszeit", EINSTELLUNGEN, "Arbeitszeit"),
    Recht("einstellungen.arbeitsorte", EINSTELLUNGEN, "Arbeitszeit: Adressen der Arbeitsorte",
          "Von diesen Internet-Adressen aus stempelt der erste Seitenaufruf automatisch „Kommen“ "
          "(ADR 0231). Vorgabe: nur Admin."),
    Recht("einstellungen.mitglieder", EINSTELLUNGEN, "Mitglieder (Vorgabe Beitrag, Nummern)"),
    Recht("einstellungen.spenden", EINSTELLUNGEN, "Angaben für Zuwendungsbestätigungen",
          "Steuerbegünstigte Zwecke, Finanzamt, Bescheid, Unterschrift, Nummernkreis."),
    Recht("einstellungen.rollen", EINSTELLUNGEN, "Rollen und Rechte",
          "Nur Rechte, die man selbst hat, lassen sich weitergeben."),
    Recht("protokoll.sehen", EINSTELLUNGEN, "Änderungsprotokoll ansehen"),
    Recht("system.mails", EINSTELLUNGEN, "Gesendete Mails ansehen",
          "Archiv aller Mails, die das Programm verschickt hat – mit Empfängern und Inhalt. "
          "Jeder Abruf einer Mail wird protokolliert."),
    Recht("system.status", EINSTELLUNGEN, "Sicherungsstand und Version sehen"),
    Recht("system.anleitung", EINSTELLUNGEN, "Betriebsanleitung und Übergabe-Notizen lesen",
          "Die Anleitung für die Betreuung der Installation als PDF, mit den Angaben zu dieser "
          "Installation und den Übergabe-Notizen der Tafel. Für Admins und z. B. den Vorstand."),
    Recht("system.uebergabe", EINSTELLUNGEN, "Übergabe-Notizen pflegen",
          "Die Notizen für eine Nachfolge anlegen, ändern und löschen. Zusätzlich zum Lesen."),
    Recht("system.update", EINSTELLUNGEN, "Programm aktualisieren (Update starten)",
          "Neue oder ältere Version einspielen. Vorher wird gesichert."),
    Recht("system.sicherung", EINSTELLUNGEN, "Sicherungen starten, Sicherungsaufträge einstellen",
          "Ziele, Zeitpläne und Aufbewahrung der Sicherungen auf dem Server."),
]  # fmt: skip


def _module_einsammeln() -> None:
    """Rechte und Vorgaben der zuschaltbaren Module (ADR 0049); Bereich = Titel des Moduls."""
    from apps.core import module

    for m in module.alle():
        KATALOG.extend(Recht(code, m.titel, bezeichnung, hilfe)
                       for code, bezeichnung, hilfe in m.rechte)  # fmt: skip
        for rolle, codes in m.vorgaben.items():
            VORGABEN.setdefault(rolle, []).extend(codes)


_EINLASS = ["einlass.nutzen", "einlass.abholung", "einlass.zahlung", "einlass.sonderaktion",
            "einlass.nachtragen",
            "kasse.sehen", "kunden.liste", "kunden.ansehen", "kunden.notizen",
            "kunden.dokument_foto", "kunden.exportieren"]  # fmt: skip

# Rechte der mitgelieferten Rollen: genau das Verhalten vor ADR 0033.
VORGABEN = {
    "Büro": _EINLASS + [
        "mitarbeitende.geburtstage",
        "einlass.ausnahme", "kasse.einzelbuchungen", "konto.korrektur",
        "kunden.alle_ausgabestellen", "sonderaktionen.verwalten", "kunden.stammdaten",
        "kunden.kontakt",
        "kunden.besondere_kategorie", "kunden.sperren_alle", "kunden.abholungen_alle",
        "kunden.konto", "kunden.anmerkungen", "kunden.notizen_loeschen", "kunden.dokumente",
        "kunden.dokumente_verwalten", "kunden.historie", "kunden.ausweis", "kunden.auskunft",
        "kunden.nachrichten",
        "kunden.importieren", "antraege.sehen", "antraege.bearbeiten", "antraege.aufnehmen",
        "statistik.sehen", "adressen.sehen", "adressen.bearbeiten", "adressen.importieren",
        "spenden.sehen", "spenden.erfassen", "spenden.bestaetigen", "mitglieder.sehen",
        "mitglieder.bearbeiten", "serienbriefe.erstellen", "formulare.drucken",
        "formulare.verwalten",
    ],
    # Neuaufnahmen: Anträge ansehen/bearbeiten und in den Kundenstamm aufnehmen, dazu Kunden
    # suchen/ansehen (Dublettenprüfung) und den Kundenausweis drucken.
    "Aufnahme": [
        "antraege.sehen", "antraege.bearbeiten", "antraege.aufnehmen",
        "kunden.liste", "kunden.ansehen", "kunden.ausweis",
    ],
    "Ausgabestelle": [*_EINLASS, "formulare.drucken"],
    "Verteilung": ["formulare.drucken"],  # sonst nur, was Module mitbringen (Dienstplan sehen)
    "Kiosk": [],
    "Fahrer": [],
    "Beifahrer": [],
    "Personalverwaltung": ["personal.sehen", "einstellungen.arbeitszeit"],
}  # fmt: skip

_module_einsammeln()
NACH_CODE = {r.code: r for r in KATALOG}
ALLE = frozenset(NACH_CODE)


def bereiche(codes=None) -> list[tuple[str, list[Recht]]]:
    """Katalog nach Bereich gruppiert, in fester Reihenfolge (für die Oberfläche).

    Rechte ausgeschalteter Module (ADR 0049) fehlen.
    """
    from apps.core import module

    aus = module.ausgeschaltete_rechte()
    gruppen: dict[str, list[Recht]] = {}
    for r in KATALOG:
        if (codes is None or r.code in codes) and r.code not in aus:
            gruppen.setdefault(r.bereich, []).append(r)
    return list(gruppen.items())
