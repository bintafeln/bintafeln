"""Auskunft nach Art. 15 DSGVO zu Mitarbeitenden als PDF (ADR 0021).

Vollständig, also auch mit den Personaldaten (Verträge, Abwesenheiten, Stunden, Arbeitszeiten).
Abrufen dürfen sie deshalb nur Admin, die Rolle Personal und die Person selbst.
"""

import datetime as dt
from decimal import Decimal

from django.utils import timezone

from apps.core.pdf import Pdf
from apps.konten import rollen, zwei_faktor
from apps.konten.models import PersonalEinstellungen, Stammdaten


def _wert(wert) -> str:
    if wert is None or wert == "":
        return ""
    if isinstance(wert, bool):
        return "ja" if wert else "nein"
    if isinstance(wert, dt.datetime):
        return f"{timezone.localtime(wert):%d.%m.%Y %H:%M}"
    if isinstance(wert, dt.date):
        return f"{wert:%d.%m.%Y}"
    if isinstance(wert, Decimal):
        return f"{wert.normalize():f}".replace(".", ",")
    return str(wert)


def _gehen(z) -> str:
    """Ende einer Zeitbuchung; mit „(Pause)“, wenn sie mit „Pause“ statt „Gehen“ endete."""
    if z.ende is None:
        return "offen"
    zusatz = " (Pause)" if z.pause else " (automatisch)" if z.ende_automatisch else ""
    return _wert(z.ende) + zusatz


def mitarbeiter_pdf(b) -> bytes:
    doc = Pdf("Auskunft nach Art. 15 DSGVO", f"Gespeicherte Daten zu {b.get_full_name() or b}")
    doc.absatz(
        "Diese Aufstellung enthält alle Angaben, die die Tafel zu Ihrem Konto und Ihrer "
        "Mitarbeit gespeichert hat. Hochgeladene Dokumente sind nur mit Titel aufgeführt; "
        "eine Kopie erhalten Sie auf Wunsch."
    )

    doc.ueberschrift("Konto")
    doc.angaben(
        [
            ("Benutzername", b.username),
            ("Name", b.get_full_name()),
            ("E-Mail", b.email),
            (
                "Rollen",
                ", ".join(r.name for r in rollen.alle_rollen() if r.name in rollen.rollen_von(b)),
            ),
            ("Beschäftigung", b.get_beschaeftigung_display()),
            ("Arbeitszeiterfassung", b.get_zeiterfassung_display()),
            ("Gehen bei automatischem Kommen", b.get_zeit_gehen_display()),
            ("Ausgabetage", b.ausgabetage),
            ("Konto angelegt am", _wert(b.date_joined)),
            ("Zuletzt angemeldet am", _wert(b.last_login)),
            ("Zwei-Faktor-Anmeldung eingerichtet", _wert(zwei_faktor.app_geraet(b) is not None)),
            ("Gesperrt am", _wert(b.gesperrt_am)),
            ("Online-Zugang gesperrt", _wert(b.zugang_gesperrt)),
        ]
    )

    unterschrift = getattr(b, "spenden_unterschrift", None)
    if unterschrift:
        doc.ueberschrift("Unterschrift für Zuwendungsbestätigungen")
        doc.absatz(
            f"Hinterlegt als „{unterschrift.name_funktion}“ (Bild der Unterschrift verschlüsselt "
            f"gespeichert, zuletzt geändert am {_wert(unterschrift.geaendert_am)})."
        )

    geraete = b.vertraute_geraete.all()
    if geraete:
        doc.ueberschrift("Vertraute Geräte (Anmeldung ohne Zwei-Faktor-Code)")
        doc.tabelle(["Gerät", "Vertraut seit", "Gültig bis", "Zuletzt benutzt"],
                    [[g.bezeichnung, _wert(g.angelegt_am), _wert(g.gueltig_bis),
                      _wert(g.zuletzt_am)] for g in geraete])  # fmt: skip

    push_geraete = b.push_abos.all()
    if push_geraete:
        doc.ueberschrift("Geräte mit eingeschalteten Nachrichten (Push)")
        doc.tabelle(["Gerät", "Eingeschaltet am"],
                    [[g.geraet or "–", _wert(g.angelegt_am)] for g in push_geraete])  # fmt: skip

    anmeldungen = b.anmeldungen.all()[:50]
    if anmeldungen:
        doc.ueberschrift("Anmeldungen und Abmeldungen (Sicherheitsprotokoll, letzte 50)")
        doc.tabelle(["Zeitpunkt", "Ergebnis", "IP-Adresse", "Browser/System"],
                    [[_wert(a.zeitpunkt), a.ergebnis, a.ip or "", a.browser]
                     for a in anmeldungen])  # fmt: skip

    m = getattr(b, "mitglied", None)
    if m:
        doc.ueberschrift("Mitgliedschaft im Verein")
        doc.angaben([("Mitgliedsnummer", m.nummer), ("Art", m.art),
                     ("Eintritt", _wert(m.eintritt)), ("Austritt", _wert(m.austritt))])  # fmt: skip
        doc.absatz("Alle Angaben zur Mitgliedschaft und zu Beiträgen enthält die Auskunft aus "
                   "dem Adressbuch.", klein=True)  # fmt: skip

    kontakte = b.ausgabestellen_kontakte.select_related("ausgabestelle")
    if kontakte:
        doc.ueberschrift("Ansprechpartner für Ausgabestellen")
        doc.tabelle(["Ausgabestelle", "Zuständigkeit", "Telefon", "E-Mail"],
                    [[k.ausgabestelle.name, k.zustaendigkeit, k.telefon, k.email]
                     for k in kontakte])  # fmt: skip

    from apps.kunden.models import StellenNachricht

    nachrichten = StellenNachricht.objects.filter(benutzer=b).select_related("stelle")
    if nachrichten:
        doc.ueberschrift("Nachrichten an die Verwaltung")
        doc.tabelle(["Geschrieben", "Ausgabestelle", "Betreff", "Nachricht", "Antwort"],
                    [[f"{timezone.localtime(n.erstellt_am):%d.%m.%Y %H:%M}",
                      n.stelle.name if n.stelle else "", n.betreff, n.text, n.antwort]
                     for n in nachrichten])  # fmt: skip

    doc.ueberschrift("Stammdaten")
    s = Stammdaten.objects.filter(benutzer=b).first()
    if s is None:
        doc.absatz("Keine Stammdaten gespeichert.")
    else:
        ohne = {"id", "benutzer", "fs_kopie_datei", "fs_kopie_typ"}
        doc.angaben(
            [
                (f.verbose_name, _wert(getattr(s, f.name)))
                for f in Stammdaten._meta.fields
                if f.name not in ohne and getattr(s, f.name) not in (None, "")
            ]
        )
        if s.fs_kopie_datei:
            doc.absatz("Eine Kopie des Führerscheins ist verschlüsselt gespeichert.", klein=True)

    doc.ueberschrift("Schulungen und Belehrungen")
    doc.tabelle(
        ["Thema", "Datum", "Gültig bis", "Anmerkung"],
        [[x.thema, _wert(x.datum), _wert(x.gueltig_bis), x.bemerkung] for x in b.schulungen.all()],
    )

    doc.ueberschrift("Dokumente")
    doc.tabelle(
        ["Titel", "Kategorie", "Dokumentdatum", "Hochgeladen"],
        [
            [d.titel, d.kategorie, _wert(d.datum), f"{_wert(d.hochgeladen_am)} {d.hochgeladen_von}"]
            for d in b.dokumente.select_related("kategorie")
        ],
    )

    doc.ueberschrift("Arbeitsverträge")
    doc.tabelle(
        ["Beginn", "Ende", "Tätigkeit", "Std./Woche", "Urlaub/Jahr", "Stundenlohn", "Monatslohn"],
        [
            [_wert(v.beginn), _wert(v.ende) or "unbefristet", v.taetigkeit, _wert(v.wochenstunden),
             _wert(v.urlaubstage), _wert(v.stundenlohn), _wert(v.monatslohn)]
            for v in b.vertraege.all()
        ],
    )  # fmt: skip

    doc.ueberschrift("Urlaub und Krankheit")
    doc.tabelle(
        ["Art", "Von", "Bis", "Tage", "Bescheinigung", "Anmerkung"],
        [
            [a.get_art_display(), _wert(a.von), _wert(a.bis), _wert(a.tage),
             _wert(a.au_vorgelegt) if a.art == "krank" else "", a.bemerkung]
            for a in b.abwesenheiten.all()
        ],
    )  # fmt: skip
    abweichend = [[u.jahr, _wert(u.anspruch), _wert(u.verfall_am)] for u in b.urlaubsjahre.all()]
    if abweichend:
        doc.abstand()
        doc.tabelle(["Urlaubsjahr", "Abweichender Anspruch", "Verfall am"], abweichend)

    doc.ueberschrift("Nachgetragene Stunden")
    doc.tabelle(
        ["Datum", "Stunden", "Anmerkung"],
        [[_wert(x.datum), _wert(x.stunden), x.bemerkung] for x in b.stunden.all()],
    )

    doc.ueberschrift("Arbeitszeiten (gestempelt)")
    doc.tabelle(
        ["Kommen", "Gehen", "Anmerkung", "Korrigiert von"],
        [
            [
                _wert(z.beginn) + (" (automatisch)" if z.automatisch else ""),
                _gehen(z),
                z.bemerkung,
                z.korrigiert_von,
            ]  # fmt: skip
            for z in b.zeitbuchungen.order_by("beginn")
        ],
    )

    from apps.core import module

    module.auskunft_mitarbeiter(b, doc)  # z. B. Fahrdienst (ADR 0049)

    jahre = PersonalEinstellungen.laden().stammdaten_loeschen_jahre
    if b.email:
        from apps.core.models import GesendeteMail

        mails = GesendeteMail.objects.filter(an__icontains=b.email).defer("text")[:200]
        if mails:
            doc.ueberschrift("Mails von bintafeln an Ihre Adresse (Archiv)")
            doc.tabelle(["Gesendet", "Betreff"],
                        [[f"{timezone.localtime(m.gesendet_am):%d.%m.%Y %H:%M}", m.betreff]
                         for m in mails])  # fmt: skip
    doc.ueberschrift("Hinweise")
    for satz in [
        "Zweck: Organisation der Mitarbeit bei der Tafel, bei Beschäftigten die Durchführung "
        "des Arbeitsverhältnisses (Art. 6 Abs. 1 lit. b und c DSGVO, § 26 BDSG).",
        "Empfänger: Die Daten nutzen nur berechtigte Personen der Tafel. Weitergabe nur, wo ein "
        "Gesetz es verlangt (z. B. Lohnabrechnung, Sozialversicherung, Finanzamt).",
        f"Speicherdauer: Nach dem Ende der Mitarbeit wird das Konto gesperrt; persönliche "
        f"Angaben und gespeicherte Daten werden {jahre} Jahre danach automatisch gelöscht.",
        "Ihre Rechte: Berichtigung, Löschung, Einschränkung der Verarbeitung, Widerspruch und "
        "Beschwerde bei einer Datenschutz-Aufsichtsbehörde.",
    ]:
        doc.absatz(satz)
        doc.abstand(1.5)
    return doc.erzeugen()
