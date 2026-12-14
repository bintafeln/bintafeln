"""Meldungen zum Fahrzeug (ADR 0155): Die Fahrer melden beim Beenden der Tour (oder danach), was
am Fahrzeug aufgefallen ist – „Lampe defekt“, „getankt“, eine Anmerkung. Die Fahrdienstleitung
(Recht ``touren.fahrten``) sieht offene Meldungen auf ihrer Startseite und hakt sie ab.

Melden darf, wer die Fahrt fahren darf (``start.darf()``), am Tag der Fahrt."""

import datetime as dt

from django.utils import timezone

from apps.touren import start
from apps.touren.models import Fahrt, Fahrzeugmeldung, Meldestand, TourenEinstellungen


class MeldungFehler(Exception):
    pass


def _name(benutzer) -> str:
    return (benutzer.get_full_name() or benutzer.get_username())[:150]


def melden(fahrt: Fahrt, benutzer, art: str, text: str) -> Fahrzeugmeldung:
    text = " ".join((text or "").split())[:500]
    if not text:
        raise MeldungFehler("Bitte kurz beschreiben, was zu melden ist.")
    if art not in Fahrzeugmeldung.Art.values:
        art = Fahrzeugmeldung.Art.SONSTIGES
    if fahrt.datum != timezone.localdate():
        raise MeldungFehler("Zu dieser Fahrt lässt sich nichts mehr melden. Bitte im Büro melden.")
    if fahrt.tour is None or not start.darf(benutzer, fahrt.tour, fahrt.datum):
        raise MeldungFehler("Sie sind für diese Tour nicht eingetragen. Bitte im Büro melden.")
    return Fahrzeugmeldung.objects.create(
        fahrzeug=fahrt.fahrzeug, fahrzeug_name=fahrt.fahrzeug_name, fahrt=fahrt,
        tour_name=fahrt.tour_name, art=art, text=text, gemeldet_von=benutzer,
        gemeldet_von_name=_name(benutzer),
    )  # fmt: skip


def melden_ohne_fahrt(fahrzeug, benutzer, art: str, text: str) -> Fahrzeugmeldung:
    """Die Fahrdienstleitung meldet zu einem beliebigen Fahrzeug, jederzeit und ohne Tour (wer
    darf, prüft die Ansicht: Recht ``touren.fahrten``)."""
    text = " ".join((text or "").split())[:500]
    if not text:
        raise MeldungFehler("Bitte kurz beschreiben, was zu melden ist.")
    if fahrzeug is None:
        raise MeldungFehler("Bitte das Fahrzeug wählen.")
    if art not in Fahrzeugmeldung.Art.values:
        art = Fahrzeugmeldung.Art.SONSTIGES
    return Fahrzeugmeldung.objects.create(
        fahrzeug=fahrzeug, fahrzeug_name=fahrzeug.name[:80], art=art, text=text,
        gemeldet_von=benutzer, gemeldet_von_name=_name(benutzer),
    )  # fmt: skip


def offene():
    return Fahrzeugmeldung.objects.filter(erledigt_am__isnull=True).select_related("fahrzeug")


def erledigen(meldung: Fahrzeugmeldung, benutzer, notiz: str = "") -> None:
    if meldung.erledigt_am is None:
        meldung.erledigt_am, meldung.erledigt_von = timezone.now(), _name(benutzer)
        meldung.erledigt_notiz = " ".join((notiz or "").split())[:300]
        meldung.save(update_fields=["erledigt_am", "erledigt_von", "erledigt_notiz"])


def wieder_oeffnen(meldung: Fahrzeugmeldung) -> None:
    meldung.erledigt_am, meldung.erledigt_von = None, ""
    meldung.stand, meldung.stand_am, meldung.stand_von = "", None, ""
    meldung.save(update_fields=["erledigt_am", "erledigt_von", "stand", "stand_am", "stand_von"])


def staende(meldung: Fahrzeugmeldung | None = None) -> list[Meldestand]:
    """Was zur Wahl steht (ADR 0222); ein schon gesetzter, inzwischen ausgeschalteter Stand
    bleibt für diese Meldung wählbar."""
    liste = list(Meldestand.objects.filter(aktiv=True))
    if meldung and meldung.stand and meldung.stand not in {s.name for s in liste}:
        alt = Meldestand.objects.filter(name=meldung.stand).first()
        liste.append(alt or Meldestand(name=meldung.stand))
    return liste


def mit_wahl(liste) -> list[Fahrzeugmeldung]:
    """Jede Meldung bekommt ``wahl``: die wählbaren Stände (der eigene bleibt immer dabei)."""
    liste = list(liste)
    aktive = staende()
    namen = {s.name for s in aktive}
    for m in liste:
        m.wahl = aktive + ([Meldestand(name=m.stand)] if m.stand and m.stand not in namen else [])
    return liste


def stand_setzen(meldung: Fahrzeugmeldung, benutzer, name: str, notiz: str = "") -> None:
    """Stand der Meldung setzen. Ein Stand, der abschließt (z. B. „Behoben“), erledigt die
    Meldung; ein anderer („In Arbeit“) lässt sie offen – auch wenn sie vorher erledigt war.
    Ohne Stand: nur die Notiz ändern (bzw. wie bisher einfach erledigen, ``erledigen()``)."""
    name = (name or "").strip()
    stand = Meldestand.objects.filter(name=name).first()
    if name and stand is None and name != meldung.stand:
        raise MeldungFehler("Diesen Stand gibt es nicht.")
    notiz = " ".join((notiz or "").split())[:300]
    if notiz:
        meldung.erledigt_notiz = notiz
    felder = ["erledigt_notiz"]
    if name and name != meldung.stand:
        meldung.stand, meldung.stand_am, meldung.stand_von = name, timezone.now(), _name(benutzer)
        felder += ["stand", "stand_am", "stand_von"]
    schliesst = stand.erledigt if stand else (meldung.erledigt_am is not None)
    if schliesst and meldung.erledigt_am is None:
        meldung.erledigt_am, meldung.erledigt_von = timezone.now(), _name(benutzer)
        felder += ["erledigt_am", "erledigt_von"]
    elif not schliesst and meldung.erledigt_am is not None:
        meldung.erledigt_am, meldung.erledigt_von = None, ""
        felder += ["erledigt_am", "erledigt_von"]
    meldung.save(update_fields=felder)


def termin_setzen(meldung: Fahrzeugmeldung, datum: str, uhrzeit: str = "", ort: str = "") -> None:
    """Termin in der Werkstatt zur Meldung (freiwillig): Datum, auf Wunsch Uhrzeit und Werkstatt.
    Ohne Datum gibt es keinen Termin. Er steht im Kalender, solange die Meldung offen ist
    (``kalender()``)."""
    from apps.core import datumstext

    datum, uhrzeit = (datum or "").strip(), (uhrzeit or "").strip()
    tag = None
    if datum:
        try:
            tag = dt.date.fromisoformat(datum)
        except ValueError:
            tag = datumstext.lesen(datum)
        if tag is None:
            raise MeldungFehler("Das Datum des Termins ist nicht lesbar (TT.MM.JJJJ).")
    zeit = None
    if tag and uhrzeit:
        try:
            zeit = dt.time.fromisoformat(uhrzeit.replace(".", ":"))
        except ValueError:
            raise MeldungFehler("Die Uhrzeit des Termins ist nicht lesbar (z. B. 09:30).") from None
    meldung.termin_am, meldung.termin_um = tag, zeit
    meldung.termin_ort = " ".join((ort or "").split())[:120] if tag else ""
    meldung.save(update_fields=["termin_am", "termin_um", "termin_ort"])


def kalender(von: dt.date, bis: dt.date) -> list[dict]:
    """Termine in der Werkstatt als Einträge für das Modul Kalender – nur zu offenen Meldungen,
    ohne Uhrzeit ganztägig. Wer sie sehen darf, prüft der Haken im Modul."""
    from django.urls import reverse

    ergebnis = []
    for m in offene().filter(termin_am__gte=von, termin_am__lt=bis):
        if m.termin_um:
            beginn = timezone.make_aware(dt.datetime.combine(m.termin_am, m.termin_um))
            ende = beginn + dt.timedelta(hours=1)
        else:
            beginn = timezone.make_aware(dt.datetime.combine(m.termin_am, dt.time()))
            ende = beginn + dt.timedelta(days=1)
        ergebnis.append({
            "titel": f"Werkstatt: {m.fahrzeug_name or 'Fahrzeug'}", "beginn": beginn, "ende": ende,
            "ganztags": m.termin_um is None, "ort": m.termin_ort, "beschreibung": m.text,
            "link": reverse("touren:meldungen"), "uid": f"touren-meldung-{m.pk}@bintafeln",
        })  # fmt: skip
    return ergebnis


def fristen_anwenden(heute: dt.date | None = None) -> int:
    """Erledigte Meldungen werden so lange aufbewahrt wie Fahrten und Lieferscheine; offene
    bleiben, bis jemand sie abhakt."""
    heute = heute or timezone.localdate()
    jahre = TourenEinstellungen.laden().aufbewahrung_jahre
    try:
        grenze = heute.replace(year=heute.year - jahre)
    except ValueError:  # 29. Februar
        grenze = heute.replace(year=heute.year - jahre, day=28)
    alt = Fahrzeugmeldung.objects.filter(erledigt_am__date__lt=grenze)
    anzahl = alt.count()
    alt.delete()
    return anzahl
