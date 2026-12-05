"""Berechnungen zu Urlaub und Stundenkonto (ADR 0018).

Vereinfachungen, die bewusst sichtbar dokumentiert sind:
- Arbeitstage sind Montag bis Freitag ohne die gesetzlichen Feiertage des Bundeslands aus den
  Tafel-Einstellungen (ADR 0019). Abweichungen (halbe Tage, regionale Feiertage) trägt man bei
  der Abwesenheit bzw. als Korrekturstunden ein.
- Tagessoll = Wochenstunden / 5.
"""

import calendar
import datetime as dt
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from apps.core.feiertage import ist_feiertag
from apps.core.models import TafelEinstellungen
from apps.konten.models import PersonalEinstellungen
from apps.personal.models import Abwesenheit, ArbeitszeitEinstellungen

NULL = Decimal("0")
# Durchschnittliche Wochen je Monat (52 Wochen / 12 Monate) für die Umrechnung Stunden- ↔ Monatslohn
WOCHEN_JE_MONAT = Decimal(52) / Decimal(12)


def monatslohn(stundenlohn, wochenstunden):
    """Brutto-Monatslohn aus Stundenlohn und Wochenstunden (Durchschnitt über das Jahr)."""
    if stundenlohn is None or not wochenstunden:
        return None
    return (stundenlohn * wochenstunden * WOCHEN_JE_MONAT).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def stundenlohn_aus_monat(monat, wochenstunden):
    """Stundenlohn, der sich aus einem Brutto-Monatslohn und den Wochenstunden ergibt."""
    if monat is None or not wochenstunden:
        return None
    return (monat / (wochenstunden * WOCHEN_JE_MONAT)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def bundesland() -> str:
    return TafelEinstellungen.laden().bundesland


def ist_arbeitstag(tag: dt.date, land: str) -> bool:
    return tag.weekday() < 5 and not ist_feiertag(tag, land)


def werktage(von: dt.date, bis: dt.date, land: str | None = None) -> int:
    """Arbeitstage Montag bis Freitag ohne Feiertage im Zeitraum (beide Tage eingeschlossen)."""
    land = bundesland() if land is None else land
    tage = (bis - von).days + 1
    return sum(1 for i in range(max(tage, 0)) if ist_arbeitstag(von + dt.timedelta(days=i), land))


def arbeitstage(abwesenheit, land: str | None = None) -> Decimal:
    if abwesenheit.tage is not None:
        return abwesenheit.tage
    return Decimal(werktage(abwesenheit.von, abwesenheit.bis, land))


def vertrag_am(vertraege, datum):
    return next((v for v in vertraege if v.gilt_am(datum)), None)


def ehemalig(person, vertraege, heute) -> bool:
    """Nicht mehr beschäftigt: das Konto ist gesperrt, oder alle Arbeitsverträge sind vor heute
    zu Ende (keiner läuft noch oder beginnt erst). Wer nie einen Vertrag hatte, ist nicht ehemalig.
    Solche Personen stehen unter „Verträge & Zeiten“ im Archiv."""
    if not person.is_active:
        return True
    return bool(vertraege) and all(v.ende and v.ende < heute for v in vertraege)


def letztes_ende(vertraege):
    return max((v.ende for v in vertraege if v.ende), default=None)


def _monatsende(jahr, monat) -> dt.date:
    return dt.date(jahr, monat, calendar.monthrange(jahr, monat)[1])


def anspruch_berechnet(vertraege, jahr: int) -> Decimal:
    """Ein Zwölftel des Jahresurlaubs je vollem Monat mit Vertrag; ab einem halben Tag wird auf
    volle Tage aufgerundet (§ 5 Abs. 2 BUrlG)."""
    summe = NULL
    for monat in range(1, 13):
        anfang, ende = dt.date(jahr, monat, 1), _monatsende(jahr, monat)
        v = next((v for v in vertraege if v.gilt_am(anfang) and v.gilt_am(ende)), None)
        if v:
            summe += v.urlaubstage / 12
    ganz = summe.to_integral_value(rounding="ROUND_FLOOR")
    if summe - ganz >= Decimal("0.5"):
        return ganz + 1
    return summe.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def verfall_standard(jahr: int) -> dt.date:
    e = PersonalEinstellungen.laden()
    tag = min(e.urlaub_verfall_tag, calendar.monthrange(jahr, e.urlaub_verfall_monat)[1])
    return dt.date(jahr, e.urlaub_verfall_monat, tag)


@dataclass
class Urlaubsstand:
    jahr: int
    anspruch: Decimal
    uebertrag: Decimal  # Rest aus dem Vorjahr
    verfall_am: dt.date
    genommen: Decimal
    verfaellt: Decimal  # Teil des Übertrags, der am Verfallsdatum verfällt (falls nicht genommen)
    verfallen: Decimal  # davon bereits verfallen (heute liegt nach dem Verfallsdatum)
    rest: Decimal


def urlaub(benutzer, jahr: int, heute: dt.date) -> Urlaubsstand:
    """Stand des Urlaubs im Jahr. Genommene Tage verbrauchen zuerst den Übertrag aus dem Vorjahr,
    soweit sie bis zum Verfallsdatum beginnen; danach verfällt der übrige Übertrag."""
    vertraege = list(benutzer.vertraege.all())
    urlaube = [a for a in benutzer.abwesenheiten.all() if a.art == Abwesenheit.Art.URLAUB]
    abweichend = {u.jahr: u for u in benutzer.urlaubsjahre.all()}
    jahre = [v.beginn.year for v in vertraege] + [a.von.year for a in urlaube]
    land = bundesland()
    uebertrag = NULL
    stand = None
    for j in range(min(jahre, default=jahr), jahr + 1):
        a = abweichend.get(j)
        anspruch = a.anspruch if a and a.anspruch is not None else anspruch_berechnet(vertraege, j)
        verfall = a.verfall_am if a and a.verfall_am else verfall_standard(j)
        im_jahr = [u for u in urlaube if u.von.year == j]
        genommen = sum((arbeitstage(u, land) for u in im_jahr), NULL)
        bis_verfall = sum((arbeitstage(u, land) for u in im_jahr if u.von <= verfall), NULL)
        verfaellt = uebertrag - min(uebertrag, bis_verfall)
        verfallen = verfaellt if heute > verfall else NULL
        stand = Urlaubsstand(
            jahr=j,
            anspruch=anspruch,
            uebertrag=uebertrag,
            verfall_am=verfall,
            genommen=genommen,
            verfaellt=verfaellt,
            verfallen=verfallen,
            rest=anspruch + uebertrag - genommen - verfallen,
        )
        # Zum Jahresende ist der Übertrag auf jeden Fall verfallen.
        uebertrag = max(anspruch + uebertrag - genommen - verfaellt, NULL)
    return stand


# --- Arbeitszeit aus Zeitbuchungen ---------------------------------------------------------

PAUSE_AB = [(Decimal("9"), Decimal("0.75")), (Decimal("6"), Decimal("0.5"))]  # § 4 ArbZG


@dataclass
class Arbeitstag:
    datum: dt.date
    buchungen: list
    gearbeitet: Decimal  # Summe der gestempelten Zeiten
    pause_gestempelt: Decimal  # Lücken zwischen Gehen und erneutem Kommen
    pause_abzug: Decimal  # zusätzlich abgezogen, damit die gesetzliche Pause erreicht ist

    @property
    def netto(self) -> Decimal:
        return self.gearbeitet - self.pause_abzug


def _stunden(zeitspanne: dt.timedelta) -> Decimal:
    return Decimal(zeitspanne.total_seconds()) / 3600


def arbeitstag(datum, buchungen, pausen_automatisch=True) -> Arbeitstag:
    """Ein Tag aus abgeschlossenen Buchungen. Fehlt gestempelte Pause, wird sie abgezogen."""
    fertig = sorted((b for b in buchungen if b.ende), key=lambda b: b.beginn)
    gearbeitet = sum((b.stunden for b in fertig), NULL)
    luecken = sum(
        (
            _stunden(b.beginn - a.ende)
            for a, b in zip(fertig, fertig[1:], strict=False)
            if b.beginn > a.ende
        ),
        NULL,
    )
    pflicht = next((p for grenze, p in PAUSE_AB if gearbeitet > grenze), NULL)
    abzug = max(pflicht - luecken, NULL) if pausen_automatisch else NULL
    return Arbeitstag(datum, list(buchungen), gearbeitet, luecken, abzug)


def arbeitstage_aus(buchungen, pausen_automatisch=True) -> list[Arbeitstag]:
    """Gruppiert Buchungen nach dem Tag des Kommens (Ortszeit), neueste zuerst."""
    tage: dict[dt.date, list] = {}
    for b in buchungen:
        tage.setdefault(timezone.localtime(b.beginn).date(), []).append(b)
    return [
        arbeitstag(d, sorted(bs, key=lambda b: b.beginn), pausen_automatisch)
        for d, bs in sorted(tage.items(), reverse=True)
    ]


@dataclass
class Monat:
    monat: dt.date
    soll: Decimal
    ist: Decimal  # von Hand eingetragene Stunden (auch Korrekturen)
    urlaub: Decimal
    krank: Decimal
    gestempelt: Decimal = NULL  # aus der Arbeitszeiterfassung, nach Pausenabzug

    @property
    def saldo(self) -> Decimal:
        return self.ist + self.gestempelt + self.urlaub + self.krank - self.soll


def konto_vertrag(vertraege, tag: dt.date):
    """Der Vertrag, für den an dem Tag ein Stundenkonto geführt wird (sonst None): Das Konto muss
    beim Vertrag eingeschaltet sein und der Tag darf nicht vor „Stundenkonto ab“ liegen."""
    v = vertrag_am(vertraege, tag)
    if v is None or not v.stundenkonto:
        return None
    if v.stundenkonto_ab and tag < v.stundenkonto_ab:
        return None
    return v


def _monat(jahr, monat, vertraege, abwesenheiten, stunden, heute, land, tage) -> Monat:
    anfang, ende = dt.date(jahr, monat, 1), min(_monatsende(jahr, monat), heute)
    soll = NULL
    for i in range((ende - anfang).days + 1):
        tag = anfang + dt.timedelta(days=i)
        v = konto_vertrag(vertraege, tag)
        if v and ist_arbeitstag(tag, land):
            soll += v.tagessoll
    gutschrift = {Abwesenheit.Art.URLAUB: NULL, Abwesenheit.Art.KRANK: NULL}
    for a in abwesenheiten:
        if anfang <= a.von <= ende:
            v = konto_vertrag(vertraege, a.von)
            if v:
                gutschrift[a.art] += arbeitstage(a, land) * v.tagessoll

    # Stunden zählen nur an Tagen, an denen das Stundenkonto geführt wird
    def zaehlt(tag):
        return anfang <= tag <= ende and konto_vertrag(vertraege, tag) is not None

    ist = sum((s.stunden for s in stunden if zaehlt(s.datum)), NULL)
    gestempelt = sum((t.netto for t in tage if zaehlt(t.datum)), NULL)
    return Monat(
        monat=anfang,
        soll=soll,
        ist=ist,
        gestempelt=gestempelt,
        urlaub=gutschrift[Abwesenheit.Art.URLAUB],
        krank=gutschrift[Abwesenheit.Art.KRANK],
    )


@dataclass
class Stundenkonto:
    vorjahre: Decimal  # Saldo bis Ende des Vorjahres
    monate: list[Monat]
    gefuehrt: bool = True  # False: bei keinem Vertrag ist das Stundenkonto eingeschaltet
    ohne_erfassung: bool = False  # nicht geführt, weil die Person keine Arbeitszeit erfasst

    @property
    def saldo(self) -> Decimal:
        return self.vorjahre + sum((m.saldo for m in self.monate), NULL)


def stundenkonto(benutzer, jahr: int, heute: dt.date) -> Stundenkonto:
    """Soll, Ist und Gutschriften für Urlaub und Krankheit je Monat bis heute, mit Vorjahren."""
    vertraege = list(benutzer.vertraege.all())
    abwesenheiten = list(benutzer.abwesenheiten.all())
    stunden = list(benutzer.stunden.all())
    erstes = min((v.beginn for v in vertraege), default=None)
    vorjahre, monate = NULL, []
    if erstes is None:
        return Stundenkonto(vorjahre, monate)
    if not any(v.stundenkonto for v in vertraege):
        return Stundenkonto(vorjahre, monate, gefuehrt=False)
    from apps.personal import arbeitszeit  # hier, weil arbeitszeit dieses Modul nutzt

    if not arbeitszeit.erfasst(benutzer):
        # Ohne Arbeitszeiterfassung gäbe es nur Soll und kein Ist – das Konto liefe ins Minus
        return Stundenkonto(vorjahre, monate, gefuehrt=False, ohne_erfassung=True)
    land = bundesland()
    tage = arbeitstage_aus(
        benutzer.zeitbuchungen.all(), ArbeitszeitEinstellungen.laden().pausen_automatisch
    )
    j, m = erstes.year, erstes.month
    while (j, m) <= (jahr, 12) and dt.date(j, m, 1) <= heute:
        werte = _monat(j, m, vertraege, abwesenheiten, stunden, heute, land, tage)
        if j < jahr:
            vorjahre += werte.saldo
        else:
            monate.append(werte)
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    return Stundenkonto(vorjahre, monate)
