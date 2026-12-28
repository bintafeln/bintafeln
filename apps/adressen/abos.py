"""Dauerspender: Spenden-Abos aus den Excel-Listen der Tafel einlesen und nach Rhythmus zeigen
(ADR 0272).

Eine Liste hat je Rhythmus ein Blatt („Monat“, „Quartal“, „Halbjahr“, „Jahr“), in der ersten Zeile
das Jahr, je Zeile einen Namen und je Abbuchung einen Betrag. Jede Liste sagt nur etwas über
**ihren** Zeitraum (vom Januar ihres Jahres bis zur letzten Abbuchung, die in ihr steht). Was sie
sagt, steht danach als ``AboAbschnitt`` an der Bankverbindung – Listen aus anderen Jahren
überschreiben einander deshalb nicht, in welcher Reihenfolge sie auch eingelesen werden. Die
Angaben am Abo selbst (Rhythmus, Betrag, letzte Zahlung) setzt nur die Liste mit dem jüngsten
Zeitraum.
"""

from __future__ import annotations

import calendar
import copy
import datetime as dt
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.adressen import doppelte
from apps.adressen.models import (
    AboAbschnitt,
    AboZeitraum,
    Adresse,
    AdressEinstellungen,
    Bankverbindung,
)

RHYTHMEN = ("monat", "quartal", "halbjahr", "jahr")
NAMEN = {"monat": "Monatlich", "quartal": "Je Quartal", "halbjahr": "Je Halbjahr",
         "jahr": "Jährlich"}  # fmt: skip
MONATE_JE = {"monat": 1, "quartal": 3, "halbjahr": 6, "jahr": 12}
HOECHSTENS = 5 * 1024 * 1024
ZEILEN_HOECHSTENS = 2000


class Fehler(Exception):
    """Meldung für die Oberfläche; es wurde nichts geändert."""


def monatsende(tag: dt.date) -> dt.date:
    return tag.replace(day=calendar.monthrange(tag.year, tag.month)[1])


def _rhythmus(blatt: str) -> str:
    name = blatt.strip().lower()
    for wort, r in (("halbjahr", "halbjahr"), ("quartal", "quartal"), ("monat", "monat"),
                    ("jahr", "jahr"), ("jähr", "jahr")):  # fmt: skip
        if wort in name:
            return r
    return ""


def _betrag(wert) -> Decimal | None:
    if wert is None or isinstance(wert, bool) or wert == "":
        return None
    try:
        if isinstance(wert, str):
            wert = wert.replace("€", "").replace(" ", "").replace(".", "").replace(",", ".")
        zahl = Decimal(str(wert)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return zahl if zahl > 0 else None


def _betragsspalten(zeile) -> list[int]:
    return [i for i, c in enumerate(zeile) if str(c or "").strip().lower() == "betrag"]


@dataclass
class Zeile:
    """Eine Person aus der Liste: was in welchem Zeitraum abgebucht wurde."""

    blatt: str
    rhythmus: str
    name: str
    # (von, bis, Betrag oder None) – lückenlos über den Zeitraum des Blatts
    stuecke: list[tuple[dt.date, dt.date, Decimal | None]] = field(default_factory=list)
    laeuft: bool = True  # bei der letzten Abbuchung des Blatts noch dabei

    @property
    def mit_betrag(self):
        return [s for s in self.stuecke if s[2]]

    @property
    def betrag(self) -> Decimal:
        return self.mit_betrag[-1][2]

    @property
    def erste(self) -> dt.date:
        return self.mit_betrag[0][0]

    @property
    def letzte(self) -> dt.date:
        return self.mit_betrag[-1][1]

    @property
    def spaeter_begonnen(self) -> bool:
        return self.erste > self.stuecke[0][0]

    @property
    def wechsel(self) -> bool:
        return len({s[2] for s in self.mit_betrag}) > 1

    @property
    def luecke(self) -> bool:
        innen = [s for s in self.stuecke if self.erste <= s[0] and s[1] <= self.letzte]
        return any(not s[2] for s in innen)


@dataclass
class Liste:
    jahr: int
    zeilen: list[Zeile]
    hinweise: list[str]

    @property
    def von(self) -> dt.date:
        return dt.date(self.jahr, 1, 1)

    @property
    def bis(self) -> dt.date:
        """Ende des jüngsten Zeitraums, über den irgendein Blatt etwas sagt."""
        return max(z.stuecke[-1][1] for z in self.zeilen)


def _zusammen(stuecke):
    """Benachbarte Stücke mit demselben Betrag zu einem."""
    fertig: list[list] = []
    for von, bis, betrag in stuecke:
        if fertig and fertig[-1][2] == betrag:
            fertig[-1][1] = bis
        else:
            fertig.append([von, bis, betrag])
    return [tuple(s) for s in fertig]


def lesen(daten: bytes) -> Liste:
    """Liest die Excel-Datei. Als abgebucht gilt eine Spalte nur, wenn in ihr bei irgendwem ein
    Betrag steht – leere Spalten am Ende (kommende Monate) sagen nichts über ein Ende."""
    import openpyxl

    if len(daten) > HOECHSTENS:
        raise Fehler("Die Datei ist zu groß (höchstens 5 MB).")
    try:
        mappe = openpyxl.load_workbook(io.BytesIO(daten), data_only=True, read_only=True)
    except Exception as fehler:  # noqa: BLE001 – alles, was keine lesbare Excel-Datei ist
        raise Fehler("Die Datei lässt sich nicht lesen. Bitte eine Excel-Datei (.xlsx) "
                     "wählen.") from fehler  # fmt: skip
    zeilen: list[Zeile] = []
    hinweise: list[str] = []
    jahre: set[int] = set()
    for blatt in mappe.worksheets:
        rhythmus = _rhythmus(blatt.title)
        if not rhythmus:
            hinweise.append(f"Blatt „{blatt.title}“ übersprungen: Der Name nennt keinen Rhythmus "
                            "(Monat, Quartal, Halbjahr, Jahr).")  # fmt: skip
            continue
        inhalt = list(blatt.iter_rows(max_row=ZEILEN_HOECHSTENS, values_only=True))
        kopf = next((i for i, z in enumerate(inhalt[:10]) if _betragsspalten(z)), None)
        if kopf is None:
            hinweise.append(f"Blatt „{blatt.title}“ übersprungen: keine Spalten „Betrag“.")
            continue
        jahr = next((int(c) for z in inhalt[:kopf + 1] for c in z
                     if isinstance(c, (int, float)) and not isinstance(c, bool)
                     and 2000 <= c <= 2100 and c == int(c)), None)  # fmt: skip
        if jahr is None:
            hinweise.append(f"Blatt „{blatt.title}“ übersprungen: Über den Spalten steht kein "
                            "Jahr.")  # fmt: skip
            continue
        jahre.add(jahr)
        spalten = _betragsspalten(inhalt[kopf])[: 12 // MONATE_JE[rhythmus]]
        namenspalte = max(spalten[0] - 1, 0)
        roh = []
        for z in inhalt[kopf + 1 :]:
            z = list(z) + [None] * (spalten[-1] + 1 - len(z))
            name = " ".join(str(z[namenspalte] or "").split())
            if not name or isinstance(z[namenspalte], (int, float)):
                continue
            roh.append((name, [_betrag(z[i]) for i in spalten]))
        gelaufen = max((i for _, werte in roh for i, w in enumerate(werte) if w), default=-1)
        if gelaufen < 0:
            hinweise.append(f"Blatt „{blatt.title}“: keine Beträge.")
            continue
        je = MONATE_JE[rhythmus]
        for name, werte in roh:
            werte = werte[: gelaufen + 1]
            if not any(werte):
                hinweise.append(f"{name} (Blatt „{blatt.title}“): kein Betrag, übersprungen.")
                continue
            stuecke = [(dt.date(jahr, n * je + 1, 1), monatsende(dt.date(jahr, n * je + je, 1)), w)
                       for n, w in enumerate(werte)]  # fmt: skip
            zeilen.append(Zeile(blatt.title, rhythmus, name, _zusammen(stuecke),
                                laeuft=bool(werte[-1])))  # fmt: skip
    if len(jahre) > 1:
        raise Fehler("Die Blätter nennen verschiedene Jahre. Bitte je Jahr eine eigene Datei.")
    if not zeilen:
        raise Fehler("In der Datei stehen keine Dauerspender. " + " ".join(hinweise))
    return Liste(jahre.pop(), zeilen, hinweise)


# --- Namen im Adressbuch finden -------------------------------------------------------------------


def _verzeichnis() -> dict[str, list[int]]:
    """Namensschlüssel → Adressen (auch über die zweite Person einer Adresse)."""
    buch: dict[str, list[int]] = {}
    for pk, vor, nach, org, vor2, nach2 in Adresse.objects.values_list(
        "pk", "vorname", "nachname", "organisation", "vorname2", "nachname2"
    ):
        schluessel = {doppelte.schluessel(vor, nach, org)}
        if vor2 or nach2:
            schluessel.add(doppelte.schluessel(vor2, nach2 or nach))
        for s in schluessel - {""}:
            buch.setdefault(s, []).append(pk)
    return buch


def zuordnen(liste: Liste) -> None:
    """Hängt an jede Zeile ``kandidaten`` (Adressen mit diesem Namen, sonst mit einem der
    Namenswörter im Nachnamen) und ``vorwahl`` – nur bei genau einem Treffer, der auf demselben
    Blatt nicht noch einmal vorkommt (auf einem anderen Blatt schon: je Rhythmus ein Abo)."""
    buch = _verzeichnis()
    treffer = {id(z): buch.get(doppelte.schluessel("", z.name), []) for z in liste.zeilen}
    oft: dict[tuple, int] = {}
    for z in liste.zeilen:
        pks = treffer[id(z)]
        if len(pks) == 1:
            oft[pks[0], z.rhythmus] = oft.get((pks[0], z.rhythmus), 0) + 1
    alle: set[int] = set()
    for z in liste.zeilen:
        pks = list(treffer[id(z)])
        z.genau = bool(pks)
        if not pks:
            woerter = [w for w in doppelte.schluessel("", z.name).split() if len(w) > 2]
            for wort in woerter[:3]:
                pks += list(Adresse.objects.filter(nachname__icontains=wort)
                            .values_list("pk", flat=True)[:15])  # fmt: skip
            pks = list(dict.fromkeys(pks))[:30]
        z.kandidaten_pks = pks
        z.vorwahl = (pks[0] if z.genau and len(pks) == 1 and oft.get((pks[0], z.rhythmus)) == 1
                     else None)  # fmt: skip
        alle.update(pks)
    adressen = Adresse.objects.in_bulk(alle)
    for z in liste.zeilen:
        z.kandidaten = sorted((adressen[pk] for pk in z.kandidaten_pks if pk in adressen),
                              key=lambda a: a.name.lower())  # fmt: skip


def nicht_in_der_liste(liste: Liste, gewaehlt: set[int]) -> list[Bankverbindung]:
    """Wer für den Zeitraum der Liste ein Spenden-Abo hat, aber nicht in ihr steht."""
    monate = _monate(liste.von, liste.bis)
    spannen = _andere_zeitraeume(liste)
    banken = Bankverbindung.objects.select_related("adresse").prefetch_related("abo_abschnitte")
    fehlen = [
        b for b in banken.exclude(adresse_id__in=gewaehlt)
        if (b.abo or b.abo_abschnitte.all()) and any(b.abos_im_monat(m, spannen) for m in monate)
    ]  # fmt: skip
    return sorted(fehlen, key=lambda b: b.adresse.name.lower())


def _andere_zeitraeume(liste: Liste) -> list[tuple]:
    """Die eingelesenen Zeiträume ohne den dieser Liste: Wird sie (noch einmal) eingelesen, zählt
    für ihren eigenen Zeitraum, was bisher über die Person bekannt ist."""
    return [(von, bis) for von, bis in AboZeitraum.spannen()
            if von > liste.bis or bis < liste.von]  # fmt: skip


def _festhalten(bank: Bankverbindung, liste: Liste, spannen: list[tuple]) -> None:
    """Wer nicht in der Liste steht und ausdrücklich nicht gestrichen wird: Der bisherige Stand
    wird für den Zeitraum der Liste festgehalten, damit er nicht als „kein Abo“ gilt."""
    je_monat = [(m, dict(bank.abos_im_monat(m, spannen))) for m in _monate(liste.von, liste.bis)]
    rhythmen = sorted({r for _, stand in je_monat for r in stand}) or [""]
    stuecke: list[list] = []
    for r in rhythmen:
        teil: list[list] = []
        for monat, stand in je_monat:
            betrag = stand.get(r)
            if teil and teil[-1][3] == betrag:
                teil[-1][2] = monatsende(monat)
            else:
                teil.append([r, monat, monatsende(monat), betrag])
        stuecke += teil
    _einsetzen(bank, liste.von, liste.bis, [tuple(s) for s in stuecke])


def _zeitraum_merken(liste: Liste) -> None:
    AboZeitraum.objects.filter(von__gte=liste.von, bis__lte=liste.bis).delete()
    if not AboZeitraum.objects.filter(von__lte=liste.von, bis__gte=liste.bis).exists():
        AboZeitraum.objects.create(von=liste.von, bis=liste.bis)


def _monate(von: dt.date, bis: dt.date) -> list[dt.date]:
    monate, tag = [], von.replace(day=1)
    while tag <= bis:
        monate.append(tag)
        tag = (tag + dt.timedelta(days=32)).replace(day=1)
    return monate


# --- Eintragen ------------------------------------------------------------------------------------


def _einsetzen(bank: Bankverbindung, von: dt.date, bis: dt.date, stuecke) -> None:
    """Ersetzt, was über ``von``–``bis`` bekannt war (in allen Rhythmen), durch ``stuecke``
    (Rhythmus, von, bis, Betrag); was davor und danach bekannt ist, bleibt. Ein Stück ohne
    Betrag heißt „kein Abo in diesem Rhythmus“, ohne Rhythmus „gar kein Abo“."""
    tag = dt.timedelta(days=1)
    for a in list(bank.abo_abschnitte.filter(von__lte=bis, bis__gte=von)):
        davor = a.von < von
        danach = a.bis > bis
        if davor and danach:
            AboAbschnitt.objects.create(bankverbindung=bank, von=bis + tag, bis=a.bis,
                                        rhythmus=a.rhythmus, betrag=a.betrag)  # fmt: skip
        if davor:
            a.bis = von - tag
            a.save()
        elif danach:
            a.von = bis + tag
            a.save()
        else:
            a.delete()
    for rhythmus, s_von, s_bis, betrag in stuecke:
        AboAbschnitt.objects.create(bankverbindung=bank, von=s_von, bis=s_bis,
                                    rhythmus=rhythmus, betrag=betrag)  # fmt: skip


def _juengster(bank: Bankverbindung, bis: dt.date, liste: Liste) -> bool:
    """Ob über die Zeit nach ``bis`` noch nichts eingelesen ist – nur dann setzt die Liste auch
    die Angaben am Abo selbst. Eine schon eingelesene jüngere Liste geht vor, auch wenn die
    Person in ihr nicht steht."""
    if AboZeitraum.objects.filter(bis__gt=liste.bis).exists():
        return False
    return not bank.abo_abschnitte.filter(bis__gt=bis).exists()


def _tag(monat: dt.date, einzugstag: int) -> dt.date:
    return monat.replace(day=min(einzugstag, calendar.monthrange(monat.year, monat.month)[1]))


def _bis_ende(z: Zeile, bis: dt.date) -> list[tuple]:
    """Die Stücke einer Zeile bis zum Ende der Liste: Ein Blatt mit seltenerem Rhythmus endet
    früher – wer bei dessen letzter Abbuchung dabei war, läuft bis zum Ende der Liste weiter,
    wer nicht, hat bis dahin kein Abo in diesem Rhythmus."""
    stuecke = list(z.stuecke)
    ende = stuecke[-1][1]
    if ende < bis:
        if z.laeuft:
            stuecke[-1] = (stuecke[-1][0], bis, stuecke[-1][2])
        elif stuecke[-1][2] is None:
            stuecke[-1] = (stuecke[-1][0], bis, None)
        else:
            stuecke.append((ende + dt.timedelta(days=1), bis, None))
    return [(z.rhythmus, *s) for s in stuecke]


def doppelt_gewaehlt(liste: Liste, wahl: dict[int, int]) -> dict[int, list[int]]:
    """Zeilen, bei denen dieselbe Adresse im selben Rhythmus mehrfach gewählt ist: Nummer der
    Zeile → die anderen Zeilen. Dieselbe Adresse auf verschiedenen Blättern ist erlaubt – je
    Rhythmus ein Abo."""
    gruppen: dict[tuple, list[int]] = {}
    for nummer, pk in wahl.items():
        gruppen.setdefault((pk, liste.zeilen[nummer].rhythmus), []).append(nummer)
    return {n: [m for m in g if m != n] for g in gruppen.values() if len(g) > 1 for n in g}


@transaction.atomic
def uebernehmen(liste: Liste, wahl: dict[int, int], kein_abo: set[int], wer: str,
                einzugstag: int | None = None) -> dict[str, int]:  # fmt: skip
    """Trägt die Liste ein. ``wahl``: Nummer der Zeile → Adresse (dieselbe Adresse darf bei
    Zeilen verschiedener Rhythmen stehen); ``kein_abo``: Bankverbindungen (pk), die nicht in der
    Liste stehen und für ihren Zeitraum kein Abo haben sollen. Liefert Zahlen für die Meldung."""
    if doppelt_gewaehlt(liste, wahl):
        raise Fehler("Dieselbe Adresse ist bei mehreren Zeilen desselben Blatts gewählt. Je "
                     "Adresse gibt es ein Spenden-Abo je Rhythmus – bitte bei einer der Zeilen "
                     "eine andere wählen.")  # fmt: skip
    if einzugstag is None:
        einzugstag = AdressEinstellungen.laden().abo_einzugstag
    zahlen = {"eingetragen": 0, "neu": 0, "kein_abo": 0, "gestrichen": 0}
    spannen = _andere_zeitraeume(liste)
    # wer fehlt und nicht gestrichen wird, behält für diesen Zeitraum seinen bisherigen Stand
    bleiben = [b for b in nicht_in_der_liste(liste, set(wahl.values())) if b.pk not in kein_abo]
    adressen = Adresse.objects.in_bulk(wahl.values())
    je_adresse: dict[int, list[Zeile]] = {}
    for nummer, pk in wahl.items():
        je_adresse.setdefault(pk, []).append(liste.zeilen[nummer])
    for pk, zeilen in je_adresse.items():
        adresse = adressen.get(pk)
        if adresse is None:
            raise Fehler("Eine gewählte Adresse gibt es nicht mehr. Bitte neu einlesen.")
        bank, neu = Bankverbindung.objects.select_for_update().get_or_create(adresse=adresse)
        # bisher kein Abo bekannt: dann beginnt es mit der ersten Zahlung dieser Liste
        unbekannt = not bank.abo
        # was die Liste über diese Person sagt, ersetzt alles Bisherige in ihrem Zeitraum
        _einsetzen(bank, liste.von, liste.bis,
                   [s for z in zeilen for s in _bis_ende(z, liste.bis)])  # fmt: skip
        # die Angaben am Abo selbst folgen einem der Abos: einem laufenden, dem häufigsten
        z = min(zeilen, key=lambda z: (not z.laeuft, RHYTHMEN.index(z.rhythmus)))
        erste = _tag(z.erste, einzugstag)
        if _juengster(bank, liste.bis, liste):
            bank.abo, bank.abo_betrag = z.rhythmus, z.betrag
            bank.abo_betrag_neu = bank.abo_betrag_ab = None
            if z.spaeter_begonnen or unbekannt:
                bank.abo_erste_zahlung = erste
            bank.abo_letzte_zahlung = None if z.laeuft else _tag(z.letzte, einzugstag)
            if not z.laeuft:
                bank.abo_naechster_einzug = None
        if (bank.abo == z.rhythmus and bank.abo_erste_zahlung
                and erste < bank.abo_erste_zahlung):  # fmt: skip
            bank.abo_erste_zahlung = erste  # eine ältere Liste kennt schon frühere Zahlungen
        bank.geaendert_von = wer
        bank.save()
        zahlen["eingetragen"] += len(zeilen)
        zahlen["neu"] += neu
    if kein_abo:
        banken = Bankverbindung.objects.select_for_update().filter(pk__in=kein_abo)
        for bank in banken.exclude(adresse_id__in=wahl.values()):
            _einsetzen(bank, liste.von, liste.bis, [("", liste.von, liste.bis, None)])
            zahlen["kein_abo"] += 1
            if bank.abo and _juengster(bank, liste.bis, liste):
                # die jüngste Liste kennt das Abo nicht mehr: es ist gestrichen
                bank.abo, bank.abo_betrag = "", None
                bank.abo_betrag_neu = bank.abo_betrag_ab = None
                bank.abo_naechster_einzug = None
                bank.abo_erste_zahlung = bank.abo_letzte_zahlung = None
                zahlen["gestrichen"] += 1
            bank.geaendert_von = wer
            bank.save()
    for bank in bleiben:
        _festhalten(bank, liste, spannen)
    _zeitraum_merken(liste)
    return zahlen


def mit_abo() -> list[Bankverbindung]:
    """Alle, bei denen ein Spenden-Abo oder ein eingelesener Verlauf steht, nach Namen."""
    banken = Bankverbindung.objects.select_related("adresse").prefetch_related("abo_abschnitte")
    liste = [b for b in banken if b.abo or b.abo_abschnitte.all()]
    return sorted(liste, key=lambda b: b.adresse.name.lower())


@transaction.atomic
def austragen(pks: set[int], wer: str) -> int:
    """Nimmt bei diesen Bankverbindungen das Spenden-Abo samt eingelesenem Verlauf heraus (IBAN
    und Mandat bleiben) – für einen sauberen Neuanfang vor dem Einlesen. Steht danach nirgends
    mehr etwas, sind auch die eingelesenen Zeiträume vergessen."""
    zahl = 0
    for bank in Bankverbindung.objects.select_for_update().filter(pk__in=pks):
        if not bank.abo and not bank.abo_abschnitte.exists():
            continue
        bank.abo_abschnitte.all().delete()
        bank.abo, bank.abo_betrag = "", None
        bank.abo_betrag_neu = bank.abo_betrag_ab = None
        bank.abo_naechster_einzug = None
        bank.abo_erste_zahlung = bank.abo_letzte_zahlung = None
        bank.geaendert_von = wer
        bank.save()
        zahl += 1
    if not AboAbschnitt.objects.exists() and not Bankverbindung.objects.exclude(abo="").exists():
        AboZeitraum.objects.all().delete()
    return zahl


# --- Übersicht ------------------------------------------------------------------------------------


def im_monat(monat: dt.date) -> list[Bankverbindung]:
    """Alle Spenden-Abos, die im Monat von ``monat`` laufen, nach Namen – wer mehrere hat (je
    Rhythmus eines), steht mit jedem einmal da. ``abo`` und ``betrag`` sind Rhythmus und Betrag
    dieses Monats, ``abo_eigen`` der am Abo gespeicherte Rhythmus, ``wahl`` der Schlüssel der
    Zeile (nur im Speicher – nie so speichern)."""
    monat = monat.replace(day=1)
    spannen = AboZeitraum.spannen()
    banken = (Bankverbindung.objects.select_related("adresse")
              .prefetch_related("abo_abschnitte"))  # fmt: skip
    liste = []
    for b in banken:
        if not (b.abo or b.abo_abschnitte.all()):
            continue
        staende = [s for s in b.abos_im_monat(monat, spannen) if s[1] and s[1] > 0]
        eigen = b.abo
        for nummer, stand in enumerate(staende):
            zeile = b if nummer == 0 else copy.copy(b)
            zeile.abo_eigen = eigen
            zeile.abo, zeile.betrag = stand
            zeile.wahl = str(b.pk) if nummer == 0 else f"{b.pk}-{stand[0]}"
            liste.append(zeile)
    liste.sort(key=lambda b: b.adresse.name.lower())
    return liste


def seit_bis(
    bank: Bankverbindung, monat: dt.date, spannen: list[tuple] | None = None,
    rhythmus: str | None = None,
) -> tuple[dt.date | None, dt.date | None]:  # fmt: skip
    """Seit wann und bis wann das Abo dieses Rhythmus (Vorgabe: das am Abo gespeicherte), das im
    ``monat`` läuft, ohne Unterbrechung läuft – so weit bekannt (``None`` = unbekannt bzw. läuft
    weiter). Ist der Beginn nicht eingetragen, gilt der älteste eingelesene Monat ohne
    Unterbrechung davor."""
    monat = monat.replace(day=1)
    eigen = getattr(bank, "abo_eigen", bank.abo)
    if rhythmus is None:
        rhythmus = eigen
    ist_eigenes = rhythmus == eigen
    # was die Listen über diesen Rhythmus sagen (ohne Rhythmus: „gar kein Abo“)
    alle = [a for a in bank.abo_abschnitte.all() if a.rhythmus in ("", rhythmus)]
    mit = [a for a in alle if a.betrag]
    tag = dt.timedelta(days=1)
    hier = next((a for a in mit if a.von <= monat <= a.bis), None)
    if hier is None:
        if ist_eigenes:
            return bank.abo_erste_zahlung, bank.abo_letzte_zahlung
        # läuft nach der jüngsten Liste weiter
        hier = max(mit, key=lambda a: a.bis, default=None)
        if hier is None:
            return None, None
    von, bis = hier.von, hier.bis
    for a in sorted(mit, key=lambda a: a.von, reverse=True):
        if a.bis + tag == von:
            von = a.von
    for a in sorted(mit, key=lambda a: a.von):
        if a.von == bis + tag:
            bis = a.bis
    erste = bank.abo_erste_zahlung if ist_eigenes else None
    vortag = von - tag
    if spannen is None:
        spannen = AboZeitraum.spannen()
    if any(a.bis == vortag for a in alle) or any(zv <= vortag <= zb for zv, zb in spannen):
        # davor ist „kein Abo“ eingelesen (oder eine Liste, in der die Person fehlt): hier hat
        # es begonnen
        seit: dt.date | None = von
    else:
        # Beginn nicht bekannt: mindestens seit dem ältesten eingelesenen Monat
        seit = min(erste, von) if erste else von
    letzte: dt.date | None = bis
    if not any(a.von == bis + tag for a in alle):
        # danach ist nichts eingelesen: es gilt, was am Abo steht – ein weiteres Abo läuft weiter
        letzte = (bank.abo_letzte_zahlung if eigen else bis) if ist_eigenes else None
        if not ist_eigenes and any(zb > bis for _, zb in spannen):
            letzte = bis  # eine jüngere Liste ist eingelesen und kennt es nicht mehr
    return seit, letzte


def weitere(bank: Bankverbindung) -> list[dict]:
    """Die Abos aus den Dauerspender-Listen neben dem am Abo eingetragenen – je Rhythmus der
    jüngste Stand mit Betrag: Rhythmus, Name, Betrag, seit, bis (``None`` = läuft weiter)."""
    spannen = AboZeitraum.spannen()
    liste = []
    for r in RHYTHMEN:
        if r == bank.abo:
            continue
        mit = [a for a in bank.abo_abschnitte.all() if a.rhythmus == r and a.betrag]
        if not mit:
            continue
        letzter = max(mit, key=lambda a: a.bis)
        seit, bis = seit_bis(bank, letzter.bis, spannen, r)
        liste.append({"rhythmus": r, "name": NAMEN[r], "betrag": letzter.betrag,
                      "seit": seit, "bis": bis})  # fmt: skip
    return liste


def verlauf(bank: Bankverbindung) -> list[dict]:
    """Was die eingelesenen Listen über die Abos dieser Adresse sagen, zum Anzeigen: je Abschnitt
    von, bis, Betrag, Name des Rhythmus und ``laeuft`` – der Abschnitt endet nur, weil die jüngste
    Liste dort endet; das Abo selbst läuft danach weiter (dann ist „bis“ kein Ende)."""
    spannen = AboZeitraum.spannen()
    juengste = max((bis for _, bis in spannen), default=None)
    danach = (juengste + dt.timedelta(days=1)) if juengste else None
    spaeter = dict(bank.abos_im_monat(danach, spannen)) if danach else {}
    return [
        {"von": a.von, "bis": a.bis, "betrag": a.betrag, "name": NAMEN.get(a.rhythmus, ""),
         "laeuft": bool(a.betrag and a.bis == juengste and a.rhythmus in spaeter)}
        for a in bank.abo_abschnitte.all()
    ]  # fmt: skip


def namensteile(adresse) -> tuple[str, str]:
    """(Nachname, Vorname) für getrennte Spalten: bei zwei Personen beide Vornamen („Erika und
    Max“), verschiedene Nachnamen ebenso; eine Organisation steht mit ihrem Namen beim Nachnamen."""
    personen = [p for p in adresse.personen if p[2] or p[3]]
    if adresse.art == adresse.Art.ORGANISATION or not personen:
        return adresse.name, ""
    nachnamen = list(dict.fromkeys(p[3] for p in personen if p[3]))
    return " und ".join(nachnamen), " und ".join(p[2] for p in personen if p[2])


def uebersicht(monat: dt.date) -> list[dict]:
    """Je Rhythmus die Dauerspender des Monats mit Summe je Abbuchung, nach Nachname, Vorname."""
    alle = im_monat(monat)
    spannen = AboZeitraum.spannen()
    gruppen = []
    for r in RHYTHMEN:
        zeilen = [b for b in alle if b.abo == r]
        for b in zeilen:
            b.seit, b.bis = seit_bis(b, monat, spannen, r)
            b.nachname, b.vorname = namensteile(b.adresse)
        zeilen.sort(key=lambda b: (b.nachname.lower(), b.vorname.lower()))
        gruppen.append({"rhythmus": r, "name": NAMEN[r], "zeilen": zeilen,
                        "summe": sum((b.betrag for b in zeilen), Decimal("0.00"))})  # fmt: skip
    return gruppen


def beispieldatei() -> bytes:
    """Excel-Datei im Format der Dauerspender-Liste: je Rhythmus ein Blatt, über den Spalten das
    Jahr, eine erfundene Zeile (``apps.core.beispieldatei``)."""
    from apps.core import beispieldatei as bsp

    jahr = dt.date.today().year
    monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
              "September", "Oktober", "November", "Dezember"]  # fmt: skip
    blaetter = [
        ("Monat", monate, 10),
        ("Quartal", [f"Quartal {n}" for n in range(1, 5)], 30),
        ("Halbjahr", ["Halbjahr 1", "Halbjahr 2"], 60),
        ("Jahr", ["Jahr"], 120),
    ]
    return bsp.xlsx([
        (titel, [[None, jahr, *spalten],
                 ["Lfd.Nr.", "Zahlungsempfänger", *["Betrag"] * len(spalten)],
                 [1, "Beispiel, Erika", *[betrag] * len(spalten)]])
        for titel, spalten, betrag in blaetter
    ])  # fmt: skip
