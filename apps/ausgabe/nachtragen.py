"""Abholungen nachtragen (ADR 0091): Kunden, die da waren, aber am Einlass nicht eingetragen
werden konnten (Technik, Papierliste).

Mit ``einlass.nachtragen`` geht das für heute und gestern an den eigenen Ausgabestellen und nur,
wenn die Ampel an dem Tag nicht Rot gezeigt hätte. ``einlass.nachtragen_alle`` (Admin) erlaubt
jeden vergangenen Tag und auch rote Fälle. Der Betrag ist das, was bar gezahlt wurde; Buchung und
Kasse laufen wie am Einlass über ``konto.abholung_buchen`` mit dem Tag der Abholung.
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.ausgabe import ampel, ausgabetag, konto
from apps.ausgabe.models import AusgabeEinstellungen
from apps.konten import rollen
from apps.kunden import zugang
from apps.kunden.models import Abholung, Haushalt, KundenEinstellungen

TAGE_OHNE_ADMIN = 1  # heute und gestern


class NachtragFehler(Exception):
    pass


@dataclass
class Zeile:
    h: Haushalt
    beitrag: Decimal
    bewertung: ampel.Bewertung
    schon: list = field(default_factory=list)  # Abholungen an dem Tag
    gruppe: str = ""

    @property
    def rot(self) -> bool:
        return not self.bewertung.darf_abholen

    @property
    def hauptperson(self):
        return next((p for p in self.h.personen.all() if p.ist_hauptperson), None)

    @property
    def gruende(self) -> str:
        return "; ".join(m.text for m in self.bewertung.meldungen if m.farbe == ampel.ROT)


def alle_tage(benutzer) -> bool:
    return rollen.hat_recht(benutzer, "einlass.nachtragen_alle")


def fruehester_tag(benutzer, heute: dt.date | None = None) -> dt.date | None:
    """Frühester erlaubter Tag; None = unbegrenzt."""
    heute = heute or timezone.localdate()
    return None if alle_tage(benutzer) else heute - dt.timedelta(days=TAGE_OHNE_ADMIN)


def tag_pruefen(benutzer, datum: dt.date) -> None:
    heute = timezone.localdate()
    if datum > heute:
        raise NachtragFehler("Abholungen in der Zukunft lassen sich nicht nachtragen.")
    frueh = fruehester_tag(benutzer, heute)
    if frueh and datum < frueh:
        raise NachtragFehler("Nur heute und gestern lassen sich nachtragen; ältere Tage trägt "
                             "ein Admin nach.")  # fmt: skip


def _haushalte():
    return Haushalt.objects.select_related("kundengruppe__ausgabestelle").prefetch_related(
        "personen", "sperren", "ausnahmen", "abholungen__ausgabestelle")  # fmt: skip


def zeile(h: Haushalt, datum: dt.date, stelle) -> Zeile:
    e = AusgabeEinstellungen.laden()
    kind_bis = KundenEinstellungen.laden().kind_bis_alter
    schon = [a for a in h.abholungen.all() if a.datum == datum]
    if schon:  # was an dem Tag wirklich bar gezahlt wurde, nicht der Beitrag
        from apps.ausgabe import konto

        konto.mit_bar_gezahlt(h, schon)
    return Zeile(
        h=h,
        beitrag=e.beitrag_fuer(h, datum, kind_bis, stelle=stelle),
        bewertung=ampel.bewerten(h, datum, stelle, e),
        schon=schon,
        gruppe=h.kundengruppe.name if h.kundengruppe else "",
    )


def _damals(stelle, datum: dt.date, heute: dt.date):
    """Für einen früheren Tag: wer damals in einer Gruppe der Stelle war, die an dem Tag dran war,
    inzwischen aber woanders ist (Kundennummer → Name der Gruppe), und wer erst danach in seine
    heutige Gruppe kam. So lässt sich die letzte Abholung an einer geschlossenen Ausgabestelle
    nachtragen, und niemand steht an einem Tag, an dem er dort noch gar nicht war."""
    from apps.kunden.gruppen import _am
    from apps.kunden.models import Gruppenzeit, Kundengruppe

    if datum >= heute:
        return {}, set()
    if ausgabetag.sonderausgabe(stelle, datum) is None:
        kuerzel = ampel.WOCHENTAGE[datum.weekday()]
        gruppen = [g.pk for g in Kundengruppe.objects.filter(ausgabestelle=stelle)
                   if kuerzel in ampel.wochentage(g.wochentage)]  # fmt: skip
    else:
        gruppen = [g.pk for g in ausgabetag.gruppen_am(stelle, datum)]
    frueher = dict(
        Gruppenzeit.objects.filter(
            _am(datum), kundengruppe__in=gruppen, bis__isnull=False
        ).values_list("kundennummer", "gruppe_name")
    )
    spaeter = set(
        Gruppenzeit.objects.filter(bis__isnull=True, von__gt=datum,
                                   kundengruppe__ausgabestelle=stelle)
        .values_list("kundennummer", flat=True)
    )  # fmt: skip
    return frueher, spaeter


def liste(benutzer, stelle, datum: dt.date) -> list[Zeile]:
    """Alle aktiven Haushalte der Kundengruppen, die an dem Tag dran waren, dazu alle, die an dem
    Tag an der Stelle schon eingetragen sind. Für frühere Tage nach dem Stand von damals."""
    gruppen = ausgabetag.gruppen_am(stelle, datum)
    frueher, spaeter = _damals(stelle, datum, timezone.localdate())
    haushalte = zugang.filtern(_haushalte().filter(
        (Q(kundengruppe__in=gruppen, status=Haushalt.Status.AKTIV)
         & ~Q(kundennummer__in=spaeter))
        | Q(kundennummer__in=list(frueher), status=Haushalt.Status.AKTIV)
        | Q(abholungen__datum=datum, abholungen__ausgabestelle=stelle)
    ).distinct(), benutzer).order_by("kundennummer")  # fmt: skip
    zeilen = [zeile(h, datum, stelle) for h in haushalte]
    for z in zeilen:
        if z.h.kundennummer in frueher:
            z.gruppe = f"{frueher[z.h.kundennummer]} (damals)"
    return zeilen


def einzeln(benutzer, kundennummer: str, stelle, datum: dt.date) -> Zeile:
    h = zugang.haushalt(benutzer, kundennummer, _haushalte())
    return zeile(h, datum, stelle)


@transaction.atomic
def eintragen(benutzer, z: Zeile, datum: dt.date, stelle, betrag: Decimal, von: str) -> Abholung:
    """Trägt eine Abholung nach; ``betrag`` = bar gezahlt (zugleich der Beitrag)."""
    tag_pruefen(benutzer, datum)
    if betrag is None or betrag < 0:
        raise NachtragFehler("Bitte einen Betrag eintragen (auch 0).")
    if z.rot and not alle_tage(benutzer):
        raise NachtragFehler(f"Die Ampel hätte Rot gezeigt ({z.gruende}); das trägt ein Admin "
                             "nach.")  # fmt: skip
    abholung = Abholung.objects.create(
        haushalt=z.h, datum=datum, beitrag=betrag, ausgabestelle=stelle, eingetragen_von=von,
        erfasst_am=timezone.now(), nachgetragen=True,
    )  # fmt: skip
    konto.abholung_buchen(abholung, betrag, betrag, AusgabeEinstellungen.laden(), stelle, von)
    Haushalt.objects.filter(pk=z.h.pk).filter(
        Q(letzter_besuch__isnull=True) | Q(letzter_besuch__lt=datum)
    ).update(letzter_besuch=datum)  # fmt: skip
    return abholung
