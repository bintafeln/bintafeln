"""bintafeln lernt die DATEV-Konten (ADR 0243).

Selbst: Wählt jemand an einer Buchung das DATEV-Konto (``konto_setzen``), hängt bintafeln es an
eine Kategorie – an die vorhandene ohne Konto, sonst an die Kategorie mit diesem Konto, die es bei
Bedarf anlegt. Die Kategorie gilt dann sofort für gleiche Umsätze (``kategorien.gleiche_setzen``)
und wird künftig nach jedem Abruf vom selben Empfänger übernommen (``kategorien.lernen``). So
landet immer weniger auf dem Sammelkonto.

Vom Steuerbüro: Gibt es den fertig gebuchten Buchungsstapel zurück, findet ``auswerten`` über das
Belegfeld (U<Nummer>, A<Nummer>) die Buchungen von bintafeln wieder und schlägt vor, wo das
Steuerbüro anders gebucht hat. Übernommen wird nur, was jemand abhakt.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import transaction

from apps.bank import datev, datev_konten, kategorien
from apps.bank.models import Bankkonto, DatevEinstellungen, DatevKonto, Kategorie, Umsatz


class LernFehler(ValueError):
    pass


def waehlbar(zeile: datev.Zeile) -> bool:
    """An dieser Zeile lässt sich das Konto wählen: Es kommt aus einer Kategorie oder vom
    Sammelkonto – nicht bei Spenden, Umbuchungen und Abrechnungen, die feste Konten haben."""
    return zeile.herkunft == "Kontoumsatz" and zeile.quelle[:2] in ("k:", "u:")


def _kategorie_fuer(konto: str) -> Kategorie:
    """Die Kategorie mit diesem DATEV-Konto; gibt es keine, bekommt es die gleichnamige Kategorie
    oder es entsteht eine mit dem Namen des Kontos aus der Kontenliste."""
    kat = (Kategorie.objects.filter(datev_konto=konto, aktiv=True)
           .order_by("ober_id", "reihenfolge", "pk").first())  # fmt: skip
    if kat:
        return kat
    bezeichnung = DatevKonto.objects.filter(nummer=konto).values_list("bezeichnung", flat=True)
    name = (bezeichnung.first() or "").strip() or f"DATEV {konto}"
    gleichnamig = Kategorie.objects.filter(name=name).first()
    if gleichnamig and not gleichnamig.datev_konto:
        # gleichnamige Kategorie ohne eigenes Konto: Sie bekommt es
        gleichnamig.datev_konto = konto
        gleichnamig.aktiv = True
        gleichnamig.save(update_fields=["datev_konto", "aktiv"])
        return gleichnamig
    if gleichnamig:
        name = f"{name} ({konto})"
    return Kategorie.objects.create(name=name[:80], datev_konto=konto)


@dataclass
class Gesetzt:
    kategorie: Kategorie
    neu_angelegt: bool
    gleiche: int  # weitere Umsätze, die mitgezogen sind
    kategorie_geaendert: bool  # das Konto wurde an der vorhandenen Kategorie eingetragen


@transaction.atomic
def konto_setzen(u: Umsatz, konto: str, wer: str) -> Gesetzt:
    """Das DATEV-Konto für einen Umsatz wählen – gemerkt über die Kategorie (siehe oben)."""
    konto = datev_konten.nummer(konto)
    e = DatevEinstellungen.laden()
    if not konto or not datev.konto_gueltig(konto, e.sachkontenlaenge):
        raise LernFehler("Bitte ein Konto aus der Liste wählen.")
    if (
        u.umbuchung
        or u.ausgleich
        or u.spende_id
        or u.stand == Umsatz.Stand.SPENDE
        or u.teile.exists()
    ):
        raise LernFehler("Spenden und Umbuchungen haben feste Gegenkonten – die stehen unter "
                         "„Finanzen → Einstellungen → DATEV-Export“.")  # fmt: skip
    kat = u.kategorie
    if kat is not None and not datev._kategorie_angaben(kat)[0]:
        # Kategorie ohne Konto: das Konto gehört an die Kategorie – damit gilt es für alle ihre
        # Umsätze, auch die künftigen
        kat.datev_konto = konto
        kat.save(update_fields=["datev_konto"])
        return Gesetzt(kat, False, 0, True)
    vorher = Kategorie.objects.count()
    kat = _kategorie_fuer(konto)
    kategorien.setzen(u, kat, wer)
    gleiche = kategorien.gleiche_setzen(u, wer)
    return Gesetzt(kat, Kategorie.objects.count() > vorher, gleiche, False)


# --- Rückmeldung vom Steuerbüro ---


@dataclass
class Gebucht:
    konto: str
    gegenkonto: str
    beleg: str
    betrag: str


_SPALTEN = {
    "konto": ("konto",),
    "gegenkonto": ("gegenkonto",),
    "beleg": ("belegfeld 1", "belegfeld1"),
    "betrag": ("umsatz",),
}


def lesen(name: str, roh: bytes) -> list[Gebucht]:
    """Buchungen aus einem DATEV-Buchungsstapel (CSV wie von bintafeln erzeugt, oder Excel)."""
    from apps.datenimport import lesen as tabellen

    try:
        zeilen = tabellen.lesen(name, roh)[0].zeilen
    except tabellen.LeseFehler as fehler:
        raise LernFehler(str(fehler)) from fehler
    for i, z in enumerate(zeilen[:5]):  # noqa: B007 – i gilt nach der Schleife
        klein = [datev_konten.normal(w) for w in z]
        spalten = {}
        for schluessel, anfaenge in _SPALTEN.items():
            for j, w in enumerate(klein):
                if any(w.startswith(a) for a in anfaenge) and j not in spalten.values():
                    if schluessel == "konto" and w != "konto":
                        continue
                    spalten[schluessel] = j
                    break
        if len(spalten) == len(_SPALTEN):
            break
    else:
        raise LernFehler(f"{name}: kein DATEV-Buchungsstapel (es fehlen die Spalten Umsatz, Konto, "
                         "Gegenkonto und Belegfeld 1).")  # fmt: skip
    gebucht = []
    for z in zeilen[i + 1 :]:
        z = [*z, *[""] * 10]
        beleg = z[spalten["beleg"]].strip()
        if not beleg:
            continue
        gebucht.append(Gebucht(datev_konten.nummer(z[spalten["konto"]]),
                               datev_konten.nummer(z[spalten["gegenkonto"]]), beleg,
                               z[spalten["betrag"]]))  # fmt: skip
    return gebucht


@dataclass
class Auswertung:
    gefunden: int = 0
    gleich: int = 0
    unbekannt: int = 0  # Belege, die nicht aus bintafeln stammen oder nicht mehr da sind
    vorschlaege: list[datev_konten.Vorschlag] = field(default_factory=list)


_BELEG = re.compile(r"^([UA])(\d+)(?:-(\d+))?$")


def _unsere(gebucht: list[Gebucht]) -> dict[str, list[datev.Zeile]]:
    """Die Zeilen, die bintafeln heute für dieselben Belege erzeugen würde."""
    pks, schluessel = set(), set()
    for g in gebucht:
        t = _BELEG.match(g.beleg)
        if t and t.group(1) == "U":
            pks.add(int(t.group(2)))
        elif t:
            schluessel |= {f"abrechnung-{t.group(2)}-ein", f"abrechnung-{t.group(2)}-aus"}
    belege = {g.beleg for g in gebucht}
    e = DatevEinstellungen.laden()
    zeilen: dict[str, list[datev.Zeile]] = defaultdict(list)
    umsaetze = Umsatz.objects.filter(pk__in=pks) | Umsatz.objects.filter(schluessel__in=schluessel)
    for u in umsaetze.select_related("konto", "kategorie__ober", "spende").prefetch_related(
            "kategorieteile__kategorie__ober"):  # fmt: skip
        for z in datev._zeilen(u, e):
            if z.beleg in belege:
                zeilen[z.beleg].append(z)
    return zeilen


def auswerten(gebucht: list[Gebucht]) -> Auswertung:
    geldkonten = set(Bankkonto.objects.exclude(datev_konto="")
                     .values_list("datev_konto", flat=True))  # fmt: skip
    unsere = _unsere(gebucht)
    a = Auswertung()
    je_quelle: dict[str, Counter] = defaultdict(Counter)
    aktuell: dict[str, str] = {}
    for g in gebucht:
        zeilen = unsere.get(g.beleg)
        if not zeilen:
            a.unbekannt += 1
            continue
        a.gefunden += 1
        sach = g.gegenkonto if g.konto in geldkonten else (
            g.konto if g.gegenkonto in geldkonten else g.gegenkonto)  # fmt: skip
        z = zeilen[0]
        if sach == z.gegenkonto:
            a.gleich += 1
            continue
        if z.quelle:
            je_quelle[z.quelle][sach] += 1
            aktuell[z.quelle] = z.gegenkonto
    namen = datev_konten.namen()
    kat_namen = {f"k:{k.pk}": k.voll for k in Kategorie.objects.select_related("ober")}
    feste = {f"e:{f}": was for f, was, *_ in datev_konten.FESTE}
    feste["e:konto_abrechnung_aus"] = "Ausgaben der Ausgabestellen"
    for quelle, zaehler in sorted(je_quelle.items()):
        konto, anzahl = zaehler.most_common(1)[0]
        grund = (f"Steuerbüro buchte {anzahl}× auf {konto} {namen.get(konto, '')}".strip()
                 + (f" statt {aktuell[quelle]}" if aktuell.get(quelle) else ""))  # fmt: skip
        art, _, wert = quelle.partition(":")
        if art == "u":
            umsatz = Umsatz.objects.filter(pk=int(wert)).first()
            if umsatz is None:
                continue
            was = (f"Umsatz vom {umsatz.datum:%d.%m.%Y}, {umsatz.betrag} € – "
                   f"{umsatz.name or umsatz.zweck}")  # fmt: skip
            a.vorschlaege.append(datev_konten.Vorschlag(quelle, was[:120], konto, grund,
                                                        "Einzelne Umsätze"))  # fmt: skip
        elif art == "k":
            a.vorschlaege.append(
                datev_konten.Vorschlag(
                    quelle, f"Kategorie „{kat_namen.get(quelle, wert)}“", konto, grund, "Kategorien"
                )
            )
        elif art == "a":
            a.vorschlaege.append(datev_konten.Vorschlag(quelle, f"Ausgabe „{wert}“", konto, grund,
                                                        "Ausgaben der Ausgabestellen"))  # fmt: skip
        elif quelle in feste:
            a.vorschlaege.append(datev_konten.Vorschlag(quelle, feste[quelle], konto, grund,
                                                        "Feste Gegenkonten"))  # fmt: skip
    return a


def anwenden(kennung: str, konto: str, wer: str) -> bool:
    """Ein abgehakter Vorschlag – einzelne Umsätze über ``konto_setzen``, alles andere über
    ``datev_konten.anwenden``."""
    if kennung.startswith("u:"):
        u = Umsatz.objects.filter(pk=int(kennung[2:]) if kennung[2:].isdigit() else 0).first()
        if u is None:
            return False
        try:
            konto_setzen(u, konto, wer)
        except LernFehler:
            return False
        return True
    return datev_konten.anwenden(kennung, konto)
