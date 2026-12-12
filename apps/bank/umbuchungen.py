"""Umbuchungen zwischen eigenen Konten als Kategorie (ADR 0246): Geld, das von einem Konto der
Tafel auf ein anderes geht (Bargeld zur Bank, Sparkasse → PayPal), ist weder Einnahme noch Ausgabe
und nie eine Spende. In der Liste lässt es sich wie eine Kategorie wählen; bintafeln sucht dann im
anderen Konto die Buchung über denselben Betrag mit umgekehrtem Vorzeichen und kennzeichnet sie
gleich mit. Nach jedem Abruf geschieht das von selbst für Umsätze von einer eigenen IBAN.
"""

from __future__ import annotations

import datetime as dt

from django.db.models import Q
from django.utils import timezone

from apps.bank.models import Umsatz

TAGE = 5  # so weit dürfen die beiden Hälften einer Umbuchung auseinanderliegen
WAHL_TAGE = 31  # so weit sucht die Wahl von Hand nach einer Gegenbuchung
WER = "bintafeln (Umbuchung zwischen eigenen Konten)"
WAHL = "umbuchung"  # Wert in den Auswahlmenüs der Kategorie
OHNE_WAHL = "umbuchung_ohne"  # Filter „Umbuchungen ohne Gegenbuchung“


def _suchen(umsatz: Umsatz, gekennzeichnet: bool) -> Umsatz | None:
    """Die andere Hälfte nach den Regeln: in einem anderen Konto, gleicher Betrag mit umgekehrtem
    Vorzeichen, höchstens ``TAGE`` auseinander, keine Spende, ohne Kategorie und noch mit keiner
    anderen Buchung verknüpft. Mit ``gekennzeichnet`` nur eine, die schon als Umbuchung gilt."""
    spanne = dt.timedelta(days=TAGE)
    kandidaten = (
        Umsatz.objects.filter(
            betrag=-umsatz.betrag, kategorie__isnull=True, gebuehr_zu__isnull=True,
            datum__range=(umsatz.datum - spanne, umsatz.datum + spanne),
            umbuchung=gekennzeichnet, gegenbuchung__isnull=True,
        )
        .exclude(konto_id=umsatz.konto_id)
        .exclude(pk=umsatz.pk)
        .exclude(stand=Umsatz.Stand.SPENDE)
        .exclude(betrag__gt=0, zweck__icontains="spende")  # eine Spende wird nie Umbuchung
    )  # fmt: skip
    if not gekennzeichnet:
        # eine Entscheidung „keine Gegenbuchung“ (ausgleich = Nein) bleibt stehen
        kandidaten = kandidaten.exclude(ausgleich=False)
    return min(kandidaten, key=lambda u: (abs((u.datum - umsatz.datum).days), u.pk), default=None)


def gegenstueck(umsatz: Umsatz, gekennzeichnet: bool = False) -> Umsatz | None:
    """Die andere Hälfte. Ohne ``gekennzeichnet``: eine noch nicht gekennzeichnete Buchung, die
    passt. Mit ``gekennzeichnet`` (zum Zurücknehmen): die verknüpfte Gegenbuchung, sonst eine
    passende, die schon als Umbuchung gilt."""
    if gekennzeichnet and umsatz.gegenbuchung_id:
        return umsatz.gegenbuchung
    return _suchen(umsatz, gekennzeichnet)


def _kennzeichnen(umsatz: Umsatz, wer: str) -> None:
    from apps.bank import aufteilen

    if aufteilen.mit_spende(umsatz):
        raise ValueError(aufteilen.SPERRE)
    for teil in umsatz.kategorieteile.all():  # eine Umbuchung hat keine Kategorien
        teil.delete()
    umsatz.umbuchung, umsatz.kategorie, umsatz.kategorie_gelernt = True, None, False
    # „Spende“ ohne Spende (die Spende wurde gelöscht) ist keine mehr
    if umsatz.stand == Umsatz.Stand.OFFEN or (
            umsatz.stand == Umsatz.Stand.SPENDE and not umsatz.spende_id):  # fmt: skip
        umsatz.stand = Umsatz.Stand.UEBERGANGEN
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["umbuchung", "kategorie", "kategorie_gelernt", "stand",
                               "bearbeitet_von", "bearbeitet_am"])  # fmt: skip


def _loesen(umsatz: Umsatz) -> None:
    """Hebt die Verknüpfung auf – an beiden Hälften."""
    if umsatz.gegenbuchung_id:
        Umsatz.objects.filter(pk=umsatz.gegenbuchung_id, gegenbuchung=umsatz).update(
            gegenbuchung=None
        )
    Umsatz.objects.filter(gegenbuchung=umsatz).exclude(pk=umsatz.pk).update(gegenbuchung=None)
    umsatz.gegenbuchung = None
    umsatz.save(update_fields=["gegenbuchung"])


def _verbinden(a: Umsatz, b: Umsatz) -> None:
    """Verknüpft zwei Hälften miteinander; frühere Verknüpfungen beider fallen weg."""
    for u in (a, b):
        if u.gegenbuchung_id and u.gegenbuchung_id not in (a.pk, b.pk):
            _loesen(u)
    a.gegenbuchung, a.gegenbuchung_extern = b, False
    b.gegenbuchung, b.gegenbuchung_extern = a, False
    a.save(update_fields=["gegenbuchung", "gegenbuchung_extern"])
    b.save(update_fields=["gegenbuchung", "gegenbuchung_extern"])


def setzen(umsatz: Umsatz, wer: str) -> Umsatz | None:
    """Kennzeichnet den Umsatz als Umbuchung und – wenn es sie gibt – die Gegenbuchung im
    anderen Konto ebenso und verknüpft beide; liefert die Gegenbuchung. Nie bei einer
    übernommenen Spende."""
    if umsatz.stand == Umsatz.Stand.SPENDE:
        raise ValueError("Ein als Spende übernommener Umsatz ist keine Umbuchung.")
    _kennzeichnen(umsatz, wer)
    return anbinden(umsatz, wer)


def anbinden(umsatz: Umsatz, wer: str) -> Umsatz | None:
    """Sucht zu einer Umbuchung die Gegenbuchung (noch nicht oder schon gekennzeichnet),
    kennzeichnet sie bei Bedarf und verknüpft beide; liefert sie."""
    if umsatz.gegenbuchung_id:
        return umsatz.gegenbuchung
    anderer = _suchen(umsatz, gekennzeichnet=False) or _suchen(umsatz, gekennzeichnet=True)
    if anderer is not None:
        if not anderer.umbuchung:
            _kennzeichnen(anderer, wer)
        _verbinden(umsatz, anderer)
    return anderer


def _aufheben(umsatz: Umsatz, wer: str) -> None:
    umsatz.umbuchung = False
    umsatz.gegenbuchung, umsatz.gegenbuchung_extern = None, False
    if umsatz.ausgleich:
        umsatz.ausgleich = False  # „Nein“ bleibt, damit der nächste Abruf es nicht neu erkennt
    if umsatz.stand == Umsatz.Stand.UEBERGANGEN and umsatz.betrag > 0:
        umsatz.stand = Umsatz.Stand.OFFEN  # wieder neu zu entscheiden, z. B. doch eine Spende
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["umbuchung", "gegenbuchung", "gegenbuchung_extern", "ausgleich",
                               "stand", "bearbeitet_von", "bearbeitet_am"])  # fmt: skip


def aufheben(umsatz: Umsatz, wer: str) -> Umsatz | None:
    """Nimmt die Kennzeichnung zurück, auch an der Gegenbuchung im anderen Konto; liefert sie."""
    anderer = gegenstueck(umsatz, gekennzeichnet=True)
    _aufheben(umsatz, wer)
    if anderer is not None:
        _aufheben(anderer, wer)
    return anderer


def paaren() -> int:
    """Verknüpft Umbuchungen ohne Gegenbuchung mit einer passenden, die schon als Umbuchung
    gilt (z. B. Gegenbuchungen zu PayPal, ADR 0215); nach jedem Abruf. Liefert die Anzahl."""
    anzahl = 0
    for umsatz in ohne_gegenbuchung().order_by("datum", "pk"):
        umsatz.refresh_from_db(fields=["gegenbuchung"])
        if umsatz.gegenbuchung_id:
            continue  # eben schon als andere Hälfte drangewesen
        anderer = _suchen(umsatz, gekennzeichnet=True)
        if anderer is not None and not anderer.gegenbuchung_extern:
            _verbinden(umsatz, anderer)
            anzahl += 1
    return anzahl


def ohne_gegenbuchung_q() -> Q:
    """Umbuchungen, zu denen bintafeln keine andere Hälfte kennt (und niemand bestätigt hat,
    dass sie außerhalb liegt)."""
    # ohne die Gegenbuchungen bei PayPal: bintafeln hat sie selbst erkannt, was sie ausgleichen,
    # ist bekannt (apps/bank/ausgleich.py)
    return Q(umbuchung=True, gegenbuchung__isnull=True, gegenbuchung_extern=False) & ~Q(
        ausgleich=True
    )


def ohne_gegenbuchung():
    return Umsatz.objects.filter(ohne_gegenbuchung_q())


def kandidaten(umsatz: Umsatz, anzahl: int = 20) -> list[Umsatz]:
    """Zur Wahl von Hand: Buchungen in anderen Konten über denselben Betrag mit umgekehrtem
    Vorzeichen, höchstens ``WAHL_TAGE`` auseinander, auch mit Kategorie; keine Spenden und keine,
    die schon mit einer anderen Buchung verknüpft ist. Die nächstliegenden zuerst.

    Ein Eingang, der einmal als Spende übernommen wurde, dessen Spende es aber nicht mehr gibt
    („Spende inzwischen gelöscht“), ist keine Spende mehr und steht deshalb zur Wahl."""
    spanne = dt.timedelta(days=WAHL_TAGE)
    liste = (
        Umsatz.objects.filter(
            betrag=-umsatz.betrag, gebuehr_zu__isnull=True,
            datum__range=(umsatz.datum - spanne, umsatz.datum + spanne),
        )
        .filter(Q(gegenbuchung__isnull=True) | Q(gegenbuchung=umsatz))
        .exclude(konto_id=umsatz.konto_id)
        .exclude(pk=umsatz.pk)
        .exclude(spende__isnull=False)
        .exclude(teile__isnull=False)  # aufgeteilte Sammellastschrift
        .select_related("konto", "kategorie")
    )  # fmt: skip
    return sorted(liste, key=lambda u: (abs((u.datum - umsatz.datum).days), u.pk))[:anzahl]


def verknuepfen(umsatz: Umsatz, anderer: Umsatz, wer: str) -> None:
    """Von Hand: ``anderer`` ist die Gegenbuchung. Beide gelten danach als Umbuchung (eine
    Kategorie oder Aufteilung fällt weg) und sind miteinander verknüpft."""
    if anderer.pk not in {u.pk for u in kandidaten(umsatz, anzahl=10_000)}:
        raise ValueError("Diese Buchung passt nicht als Gegenbuchung: Sie muss in einem anderen "
                         "Konto stehen, denselben Betrag mit umgekehrtem Vorzeichen haben und "
                         "darf keine Spende sein.")  # fmt: skip
    for u in (umsatz, anderer):
        if u.spende_id or u.teile.exists():
            raise ValueError("Ein als Spende übernommener Umsatz ist keine Umbuchung.")
    for u in (umsatz, anderer):
        if (not u.umbuchung or u.kategorie_id or u.stand == Umsatz.Stand.SPENDE
                or u.kategorieteile.exists()):  # fmt: skip
            _kennzeichnen(u, wer)
    _verbinden(umsatz, anderer)


def extern(umsatz: Umsatz, ja: bool, wer: str) -> None:
    """Bestätigt (oder nimmt zurück), dass die Gegenbuchung in keinem Konto liegt, das bintafeln
    führt. Eine bestehende Verknüpfung fällt dabei weg."""
    if not umsatz.umbuchung:
        raise ValueError("Das geht nur bei einer Umbuchung.")
    if ja:
        _loesen(umsatz)
    umsatz.gegenbuchung_extern = ja
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    umsatz.save(update_fields=["gegenbuchung_extern", "bearbeitet_von", "bearbeitet_am"])


def moegliche(von: dt.date, bis: dt.date) -> list[tuple[Umsatz, Umsatz]]:
    """Paare, die nach einer Umbuchung aussehen, aber nicht gekennzeichnet sind: gleicher Betrag
    mit umgekehrtem Vorzeichen in zwei verschiedenen Konten, höchstens ``TAGE`` auseinander,
    keine Spende, keine Gebühr. Nur ein Hinweis – gekennzeichnet wird nie von selbst."""
    spanne = dt.timedelta(days=TAGE)
    offen = list(
        Umsatz.objects.filter(
            datum__range=(von - spanne, bis + spanne), umbuchung=False,
            gebuehr_zu__isnull=True, konto__isnull=False,
        )
        .exclude(stand=Umsatz.Stand.SPENDE)
        .exclude(ausgleich=False)
        .exclude(betrag=0)
        .select_related("konto")
        .order_by("datum", "pk")
    )  # fmt: skip
    eingaenge: dict = {}
    for u in offen:
        if u.betrag > 0 and "spende" not in u.zweck.lower():
            eingaenge.setdefault(u.betrag, []).append(u)
    paare, vergeben = [], set()
    for aus in offen:
        if aus.betrag >= 0 or not (von <= aus.datum <= bis):
            continue
        treffer = [
            e for e in eingaenge.get(-aus.betrag, ())
            if e.pk not in vergeben and e.konto_id != aus.konto_id
            and abs((e.datum - aus.datum).days) <= TAGE
        ]  # fmt: skip
        if treffer:
            ein = min(treffer, key=lambda e: (abs((e.datum - aus.datum).days), e.pk))
            vergeben.add(ein.pk)
            paare.append((aus, ein))
    return paare


def erkennen() -> int:
    """Nach jedem Abruf: Umsätze von oder an ein eigenes Konto (gleiche IBAN wie ein abgerufenes
    Konto, oder der Name der Tafel) bekommen die Kategorie „Umbuchung“, ihre Gegenbuchung
    ebenso. Nie, wenn schon jemand von Hand entschieden hat; liefert die Anzahl."""
    from apps.bank import spenden

    eigen = spenden.eigene()
    anzahl, erledigt = 0, set()
    offen = Umsatz.objects.filter(
        umbuchung=False, kategorie__isnull=True, bearbeitet_am__isnull=True, von_hand=False,
        gebuehr_zu__isnull=True, stand=Umsatz.Stand.OFFEN,
    ).exclude(ausgleich=False)  # fmt: skip
    for umsatz in offen.order_by("datum", "pk"):
        # eben schon als Gegenbuchung drangewesen?
        if umsatz.pk in erledigt or not spenden.umbuchung(umsatz, eigen):
            continue
        anderer = setzen(umsatz, WER)
        if anderer is not None:
            erledigt.add(anderer.pk)
        anzahl += 1
    return anzahl
