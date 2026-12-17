"""Auskunft nach Art. 15 DSGVO zu einer Adresse als PDF (ADR 0044)."""

from django.utils import timezone

from apps.core.pdf import Pdf


def _datum(wert) -> str:
    return f"{wert:%d.%m.%Y}" if wert else ""


def _einsaetze_abschnitt(doc, a) -> None:
    """Mitarbeit (Rollen des Kontos) und regelmäßige Einsätze, nur bei eingeschaltetem Modul."""
    from apps.core import module

    if a.konto_id:
        rollen = ", ".join(a.konto.groups.values_list("name", flat=True))
        if rollen:
            doc.ueberschrift("Mitarbeit")
            doc.angaben([("Rollen", rollen)])

    zeilen = []
    if module.aktiv("dienstplan"):
        from apps.dienstplan import plan as dienstplan

        zeilen += [(tag, "Dienstplan", text) for tag, text in dienstplan.einsatztage(a)]
    if module.aktiv("fahrdienst"):
        from apps.fahrdienst import plan as fahrdienst

        zeilen += [(tag, "Fahrdienst", text) for tag, text in fahrdienst.einsatztage(a)]
    if zeilen:
        doc.ueberschrift("Regelmäßige Einsätze")
        doc.tabelle(["Tag", "Bereich", "Einsatz"], [list(z) for z in zeilen],
                    breiten=[0.12, 0.23, 0.65])  # fmt: skip


def adresse_pdf(a) -> bytes:
    doc = Pdf("Auskunft nach Art. 15 DSGVO", f"Gespeicherte Daten zu {a.name}")
    doc.absatz(
        "Diese Aufstellung enthält alle Angaben, die die Tafel im Adressbuch zu Ihnen gespeichert "
        "hat. Sie dienen der Verwaltung von Spenden, Partnerschaften und Post an Sie."
    )
    doc.ueberschrift("Adresse")
    doc.angaben([
        ("Art", a.get_art_display()),
        ("Organisation", a.organisation),
        ("Ansprechperson", a.ansprechperson),
        ("Anrede", a.anrede),
        ("Titel", a.titel),
        ("Vorname", a.vorname),
        ("Nachname", a.nachname),
        ("Zweite Person", " ".join(t for t in (a.anrede2, a.vorname2, a.nachname2) if t)),
        ("Geburtsdatum", _datum(a.geburtsdatum)),
        ("Straße und Hausnummer", a.strasse),
        ("Zweite Adresszeile", a.zusatz),
        ("Post nicht zustellbar seit", _datum(a.nicht_zustellbar_seit)),
        ("PLZ und Ort", f"{a.plz} {a.ort}".strip()),
        ("Land", a.land),
        ("Telefon", a.telefon),
        ("Mobil", a.mobil),
        ("E-Mail", a.email),
        ("Weitere E-Mail-Adressen", a.email_weitere),
        ("Webseite", a.webseite),
        ("Kategorien", ", ".join(k.name for k in a.kategorien.all())),
        ("Notiz", a.notiz),
    ])  # fmt: skip
    anfragen = [f"{f.am:%d.%m.%Y} an {f.an}" for f in a.anschrift_anfragen.all()]
    if anfragen:
        doc.angaben([("Per E-Mail um die Anschrift gebeten", "; ".join(anfragen))])
    doc.ueberschrift("Einwilligungen")
    doc.angaben([
        ("Post seit", _datum(a.einwilligung_post)),
        ("E-Mail seit", _datum(a.einwilligung_email)),
        ("Name darf veröffentlicht werden seit", _datum(a.veroeffentlichen)),
    ])  # fmt: skip
    bank = getattr(a, "bank", None)
    if bank is not None:
        doc.ueberschrift("Bankverbindung und Spenden-Abo")
        doc.angaben([
            ("IBAN", bank.iban_lesbar),
            ("Zahlungsart", bank.zahlungsart_anzeige),
            ("Art des Mandats", bank.mandat_art),
            ("Mandatsreferenz", bank.mandatsreferenz),
            ("Mandat erteilt am", _datum(bank.mandat_erteilt_am)),
            ("Mandat gültig bis", _datum(bank.mandat_gueltig_bis)),
            ("Spenden-Abo", bank.abo_anzeige),
            ("Nächster Einzug am", _datum(bank.abo_naechster_einzug)),
            ("Erste Zahlung am", _datum(bank.abo_erste_zahlung)),
            ("Letzte Zahlung am", _datum(bank.abo_letzte_zahlung)),
            ("Betrag des Spenden-Abos",
             f"{bank.abo_betrag:.2f} €".replace(".", ",") if bank.abo_betrag else ""),
            ("Neuer Betrag",
             f"{bank.abo_betrag_neu:.2f} €".replace(".", ",") if bank.abo_betrag_neu else ""),
            ("Neuer Betrag gilt ab", _datum(bank.abo_betrag_ab)),
        ])  # fmt: skip
        abschnitte = list(bank.abo_abschnitte.all())
        if abschnitte:
            doc.ueberschrift("Spenden-Abo nach den eingelesenen Dauerspender-Listen")
            doc.tabelle(["Von", "Bis", "Rhythmus", "Betrag"], [
                [f"{x.von:%m.%Y}", f"{x.bis:%m.%Y}",
                 (x.rhythmus or "–") if x.betrag else f"kein Abo {x.rhythmus}".strip(),
                 f"{x.betrag:.2f} €".replace(".", ",") if x.betrag else ""]
                for x in abschnitte
            ])  # fmt: skip
    spenden = list(a.spenden.select_related("bestaetigung").order_by("datum"))
    if spenden:
        doc.ueberschrift("Spenden")
        doc.tabelle(["Datum", "Art", "Betrag/Wert", "Bezeichnung", "Bestätigung", "Dank"], [
            [f"{s.datum:%d.%m.%Y}", s.get_art_display(),
             f"{s.betrag:.2f} €".replace(".", ",") if s.betrag else "",
             s.beschreibung or s.zweck, f"Nr. {s.bestaetigung.nummer}" if s.bestaetigt else "",
             f"{s.bedankt_am:%d.%m.%Y}" if s.bedankt_am else ""]
            for s in spenden
        ], breiten=[0.13, 0.13, 0.15, 0.33, 0.13, 0.13], rechts=(2,))  # fmt: skip
        for s in spenden:
            if s.verschickt_von_hand:
                doc.absatz(f"Spende vom {s.datum:%d.%m.%Y}: Bescheinigung von Hand als "
                           "verschickt vermerkt.", klein=True)  # fmt: skip
            if s.ohne_bescheinigung:
                doc.absatz(f"Spende vom {s.datum:%d.%m.%Y}: keine Bescheinigung gewünscht "
                           "(vermerkt).", klein=True)  # fmt: skip
            if s.anmerkung:
                doc.absatz(f"Anmerkung zur Spende vom {s.datum:%d.%m.%Y}: {s.anmerkung}",
                           klein=True)  # fmt: skip
        verschickt = {s.bestaetigung for s in spenden
                      if s.bestaetigt and s.bestaetigung.versandt_am}  # fmt: skip
        for b in sorted(verschickt, key=lambda b: b.nummer):
            an = f" an {b.versandt_an}" if b.versandt_an else ""
            doc.absatz(f"Zuwendungsbestätigung Nr. {b.nummer} verschickt am "
                       f"{timezone.localtime(b.versandt_am):%d.%m.%Y} "
                       f"({b.get_versandt_weg_display()}{an}).", klein=True)  # fmt: skip
    belege = list(a.spendenbelege.order_by("hochgeladen_am"))
    if belege:
        doc.ueberschrift("Hochgeladene Spendenbelege")
        doc.tabelle(["Datei", "Jahr", "Hochgeladen am", "Dankesbrief beigelegt"], [
            [b.dateiname, str(b.jahr), f"{b.hochgeladen_am:%d.%m.%Y}",
             f"{b.beigelegt_am:%d.%m.%Y}" if b.beigelegt_am else ""]
            for b in belege
        ], breiten=[0.45, 0.1, 0.2, 0.25])  # fmt: skip
    bestaetigungen = list(a.bestaetigungen.order_by("nummer"))
    if bestaetigungen:
        doc.ueberschrift("Zuwendungsbestätigungen")
        doc.tabelle(["Nr.", "Art", "Ausgestellt am", "Betrag", "Status"], [
            [str(b.nummer), b.get_art_display(), f"{b.ausgestellt_am:%d.%m.%Y}",
             f"{b.betrag:.2f} €".replace(".", ","), "storniert" if b.storniert_am else "gültig"]
            for b in bestaetigungen
        ], breiten=[0.1, 0.35, 0.18, 0.17, 0.2], rechts=(3,))  # fmt: skip
    m = getattr(a, "mitglied", None)
    if m:
        doc.ueberschrift("Mitgliedschaft")
        from apps.mitglieder.models import MitgliederEinstellungen

        angaben = [
            ("Mitgliedsnummer", m.nummer), ("Art", m.art), ("Eintritt", _datum(m.eintritt)),
            ("Austritt", _datum(m.austritt)), ("Grund des Austritts", m.austrittsgrund),
        ]  # fmt: skip
        # Ohne Beiträge nur, was tatsächlich gespeichert ist (kein „0,00 €“).
        if MitgliederEinstellungen.mit_beitraegen() or m.jahresbeitrag:
            angaben.append(("Jahresbeitrag", f"{m.jahresbeitrag:.2f} €".replace(".", ",")))
        angaben += [("Zahlweise", m.zahlweise), ("Zahlungsart", m.zahlungsart), ("Notiz", m.notiz)]
        doc.angaben(angaben)
    if a.art == a.Art.PERSON:
        _einsaetze_abschnitt(doc, a)
    from apps.core import module

    module.auskunft_adresse(a, doc)
    from apps.serienbriefe.models import Versand

    versaende = Versand.objects.filter(empfaenger__contains=[f"a:{a.pk}"])
    if versaende:
        doc.ueberschrift("Serienbriefe")
        doc.tabelle(["Datum", "Art", "Betreff"], [
            [f"{timezone.localtime(v.am):%d.%m.%Y}", v.get_art_display(), v.betreff]
            for v in versaende
        ], breiten=[0.2, 0.2, 0.6])  # fmt: skip
    doc.ueberschrift("Verwaltung")
    doc.angaben([
        ("Angelegt am", f"{timezone.localtime(a.angelegt_am):%d.%m.%Y}"),
        ("Zuletzt geändert", f"{timezone.localtime(a.geaendert_am):%d.%m.%Y %H:%M}"
         if a.geaendert_am else ""),
        ("Erstellt am", f"{timezone.localtime():%d.%m.%Y %H:%M}"),
    ])  # fmt: skip
    return doc.erzeugen()
