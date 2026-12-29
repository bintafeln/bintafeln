"""Räume heizen (ADR 0252): Zu einer Uhrzeit soll ein Raum warm sein. Je kälter es draußen ist,
desto früher geht es los. Geprüft wird bei jeder Meldung von Home Assistant (``ablauf.melden()``),
also etwa alle 30 Sekunden; geschaltet wird über die gewöhnlichen Aufträge (``ablauf.schalten()``).
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.gebaeude import ablauf
from apps.gebaeude.models import GebaeudeEinstellungen, Geraet, Vorheizen

AUSSEN_FRISCH = dt.timedelta(hours=2)  # ältere Werte des Außenfühlers zählen nicht


def vorlauf(aussen: float | None, e: GebaeudeEinstellungen | None = None) -> int:
    """Minuten vor der Ankunft, ab denen geheizt wird. Ohne Außentemperatur der längste Vorlauf,
    damit es eher zu früh als zu spät warm wird."""
    e = e or GebaeudeEinstellungen.laden()
    if aussen is None:
        return laengster(e)
    if aussen >= e.grenze_warm:
        return e.vorlauf_warm
    if aussen >= e.grenze_mild:
        return e.vorlauf_mild
    return e.vorlauf_kalt


def laengster(e: GebaeudeEinstellungen | None = None) -> int:
    e = e or GebaeudeEinstellungen.laden()
    return max(e.vorlauf_kalt, e.vorlauf_mild, e.vorlauf_warm)


def _vom_fuehler(jetzt: dt.datetime, e: GebaeudeEinstellungen) -> float | None:
    g = e.aussen_fuehler
    if g is None or g.gemeldet_am is None or jetzt - g.gemeldet_am > AUSSEN_FRISCH:
        return None
    try:
        wert = Decimal(str(g.zustand).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return float(wert) if wert.is_finite() else None


def _vom_wetter() -> tuple[float, str] | None:
    """Die Außentemperatur aus der Kopfzeile (Modul Wetter, falls eingeschaltet)."""
    from apps.core import module

    if not module.aktiv("wetter"):
        return None
    from apps.wetter import wetter

    return wetter.aussentemperatur()


def messung(jetzt: dt.datetime | None = None, e: GebaeudeEinstellungen | None = None):
    """(Außentemperatur in °C, woher sie kommt) – vom zugeordneten Außenfühler, wenn er sich vor
    Kurzem gemeldet hat, sonst die Außentemperatur aus der Kopfzeile (Wetter). Ohne beides
    (None, "")."""
    e = e or GebaeudeEinstellungen.laden()
    jetzt = jetzt or timezone.now()
    wert = _vom_fuehler(jetzt, e)
    if wert is not None:
        return wert, f"Außenfühler „{e.aussen_fuehler.name}“"
    wetter = _vom_wetter()
    if wetter is not None:
        return wetter[0], f"Wetter in {wetter[1]}"
    return None, ""


def aussen(jetzt: dt.datetime | None = None, e: GebaeudeEinstellungen | None = None):
    """Außentemperatur in °C (siehe ``messung()``) oder None."""
    return messung(jetzt, e)[0]


def naechste_ankunft(plan: Vorheizen, jetzt: dt.datetime) -> dt.datetime | None:
    """Die nächste Ankunft, die noch bevorsteht und noch nicht vorgeheizt wurde."""
    heute = timezone.localdate(jetzt)
    if plan.wiederkehrend:
        tage = [heute + dt.timedelta(days=i) for i in range(8)]
        tage = [t for t in tage if t.weekday() in plan.tage]
    else:
        tage = [plan.datum] if plan.datum else []
    for tag in tage:
        zeit = timezone.make_aware(dt.datetime.combine(tag, plan.ankunft))
        if zeit > jetzt and zeit != plan.erledigt_fuer:
            return zeit
    return None


def start(plan: Vorheizen, ankunft: dt.datetime, minuten: int) -> dt.datetime:
    return ankunft - dt.timedelta(minutes=minuten)


def _wer(plan: Vorheizen, ankunft: dt.datetime) -> str:
    von = plan.angelegt_von
    name = (von.get_full_name() or von.get_username()) if von else "unbekannt"
    return f"Vorheizen für {timezone.localtime(ankunft):%H:%M} Uhr (geplant von {name})"


def schalten(plan: Vorheizen, ankunft: dt.datetime) -> list[str]:
    """Legt die Aufträge an; liefert, was nicht ging (z. B. nicht mehr freigegeben)."""
    wer, fehler = _wer(plan, ankunft), []
    auftraege = []
    if plan.grad is not None:
        auftraege += [(g, "setzen") for g in plan.heizkoerper.all()]
    for g in plan.schalter.all():
        auftraege.append((g, "druecken" if g.art == Geraet.Art.TASTE else "an"))
    for g, aktion in auftraege:
        try:
            ablauf.schalten(g, aktion, wer, grad=plan.grad if aktion == "setzen" else None)
        except ablauf.GebaeudeFehler as f:
            fehler.append(f"{g.name}: {f}")
    return fehler


def pruefen(jetzt: dt.datetime | None = None) -> int:
    """Startet, was jetzt fällig ist. Ergebnis: Zahl der gestarteten Vorheizungen."""
    jetzt = jetzt or timezone.now()
    if not Vorheizen.objects.filter(aktiv=True).exists():
        return 0  # nichts geplant: auch kein Wetter abrufen
    e = GebaeudeEinstellungen.laden()
    temperatur = aussen(jetzt, e)
    minuten = vorlauf(temperatur, e)
    gestartet = 0
    with transaction.atomic():
        for plan in Vorheizen.objects.select_for_update().filter(aktiv=True):
            ankunft = naechste_ankunft(plan, jetzt)
            if ankunft is None or jetzt < start(plan, ankunft, minuten):
                continue
            fehler = schalten(plan, ankunft)
            plan.erledigt_fuer, plan.gestartet_am, plan.aussen = ankunft, jetzt, temperatur
            plan.meldung = "; ".join(fehler)[:300]
            felder = ["erledigt_fuer", "gestartet_am", "aussen", "meldung"]
            if not plan.wiederkehrend:
                plan.aktiv = False
                felder.append("aktiv")
            plan.save(update_fields=felder)
            gestartet += 1
    return gestartet


def stand(plan: Vorheizen, jetzt: dt.datetime | None = None, minuten: int | None = None) -> dict:
    """Für die Liste: nächste Ankunft, voraussichtlicher Start und ob es gerade läuft."""
    jetzt = jetzt or timezone.now()
    minuten = vorlauf(aussen(jetzt)) if minuten is None else minuten
    ankunft = naechste_ankunft(plan, jetzt) if plan.aktiv else None
    return {
        "ankunft": ankunft,
        "start": start(plan, ankunft, minuten) if ankunft else None,
        "laeuft": bool(
            plan.erledigt_fuer
            and plan.gestartet_am
            and plan.gestartet_am <= jetzt < plan.erledigt_fuer
        ),  # fmt: skip
    }


def heizkoerper():
    """Zur Wahl: Heizkörper, die auf der Seite stehen und geschaltet werden dürfen."""
    return Geraet.objects.filter(art=Geraet.Art.HEIZUNG, anzeigen=True,
                                 schaltbar=True).order_by("raum", "name")  # fmt: skip


def komfortschalter():
    """Zur Wahl: Schalter und Tasten der Seite „Heizung“, z. B. die Komfortschaltung."""
    return Geraet.objects.filter(
        schalterseite=Geraet.Schalterseite.HEIZUNG,
        art__in=(Geraet.Art.LICHT, Geraet.Art.TASTE),
        anzeigen=True,
        schaltbar=True,
    ).order_by("raum", "name")


def eingerichtet() -> bool:
    return heizkoerper().exists() or komfortschalter().exists()


# --- „Jetzt vorheizen“: ein Knopf je Raum (ADR 0252, Nachtrag) ---------------------------------


@dataclass
class Raum:
    name: str
    heizkoerper: list = field(default_factory=list)
    schalter: list = field(default_factory=list)  # Komfortschaltung des Raums (Schalter, Tasten)
    ist: float | None = None  # Temperatur im Raum (der kälteste Heizkörper)
    stand: str = ""  # "" = noch nicht warm gestellt, "offen" = unterwegs, "heizt" = bestätigt


def knopfname(geraet) -> str:
    """Unter welchem Knopf ein Heizkörper oder eine Komfortschaltung steht: der Raum – ist keiner
    eingetragen, der eigene Name. So bekommt alles Freigegebene einen Knopf, auch ohne Raum."""
    return (geraet.raum or geraet.name or "").strip()


def raumnamen() -> list[str]:
    """Alle Knöpfe, die es geben kann (Räume, sonst Namen der Geräte) – zur Wahl in den
    Einstellungen."""
    geraete = [*heizkoerper(), *komfortschalter()]
    return sorted({knopfname(g) for g in geraete if knopfname(g)}, key=str.lower)


def gemeldete() -> int:
    """Wie viele Heizkörper Home Assistant gemeldet hat – freigegeben oder nicht. Für den Hinweis,
    warum auf der Seite kein Knopf steht."""
    return Geraet.objects.filter(art=Geraet.Art.HEIZUNG).count()


def freigegebene() -> int:
    return heizkoerper().count() + komfortschalter().count()


def gewaehlte_raeume(e: GebaeudeEinstellungen | None = None) -> list[str]:
    e = e or GebaeudeEinstellungen.laden()
    return [z.strip() for z in e.vorheizen_raeume.splitlines() if z.strip()]


def raeume(e: GebaeudeEinstellungen | None = None) -> list[Raum]:
    """Die Räume der Seite „Räume heizen“ mit ihrem Stand: die in den Einstellungen
    angehakten (ohne Häkchen alle), jeweils mit ihren freigegebenen Heizkörpern. Ein Heizkörper
    ohne eingetragenen Raum steht unter seinem eigenen Namen (``knopfname()``)."""
    e = e or GebaeudeEinstellungen.laden()
    wahl = gewaehlte_raeume(e)
    je_raum: dict[str, Raum] = {}

    def dabei(g):
        return knopfname(g) and (not wahl or knopfname(g) in wahl)

    geraete = [g for g in heizkoerper() if dabei(g)]
    ablauf.rueckmeldung(geraete)
    for g in geraete:
        ablauf.sollwert(g)
        je_raum.setdefault(knopfname(g), Raum(knopfname(g))).heizkoerper.append(g)
    for g in komfortschalter():
        if dabei(g):
            je_raum.setdefault(knopfname(g), Raum(knopfname(g))).schalter.append(g)
    for raum in je_raum.values():
        ist = [float(w) for w in (_zahl(g.werte.get("ist")) for g in raum.heizkoerper)
               if w is not None]  # fmt: skip
        raum.ist = min(ist) if ist else None
        # warm gestellt: jeder Heizkörper mindestens auf Komfort, jeder Schalter an. Eine Taste
        # meldet keinen Zustand – ein Raum nur mit Taste zeigt deshalb nie „heizt“.
        warm = [_zahl(g.soll) is not None and _zahl(g.soll) >= e.komfort_grad
                for g in raum.heizkoerper]  # fmt: skip
        warm += [g.zustand == "on" for g in raum.schalter if g.art != Geraet.Art.TASTE]
        if warm and all(warm):
            offen = any(g.soll_stand == "offen" for g in raum.heizkoerper)
            raum.stand = "offen" if offen else "heizt"
    return sorted(je_raum.values(), key=lambda r: r.name.lower())


def _zahl(wert) -> Decimal | None:
    try:
        zahl = Decimal(str(wert).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    return zahl if zahl.is_finite() else None


def jetzt_heizen(raum: str, benutzer) -> list[str]:
    """Stellt alle Heizkörper des Raums auf die Komforttemperatur und schaltet seine
    Komfortschaltung ein. Zurückgestellt wird nicht –
    das übernimmt die Automatik in Home Assistant. Liefert, was nicht ging; wirft
    ``GebaeudeFehler``, wenn es den Raum auf der Seite nicht gibt."""
    e = GebaeudeEinstellungen.laden()
    treffer = next((r for r in raeume(e) if r.name == raum), None)
    if treffer is None:
        raise ablauf.GebaeudeFehler("Diesen Raum gibt es hier nicht.")
    name = (benutzer.get_full_name() or benutzer.get_username()) if benutzer else "unbekannt"
    fehler = []
    wer = f"Jetzt heizen ({name})"
    auftraege = [(g, "setzen") for g in treffer.heizkoerper]
    auftraege += [(g, "druecken" if g.art == Geraet.Art.TASTE else "an") for g in treffer.schalter]
    for g, aktion in auftraege:
        try:
            ablauf.schalten(g, aktion, wer, grad=e.komfort_grad if aktion == "setzen" else None)
        except ablauf.GebaeudeFehler as f:
            fehler.append(f"{g.name}: {f}")
    return fehler


def alle_absenken(benutzer) -> list[str]:
    """Stellt die Heizkörper aller Räume der Seite auf die Absenktemperatur und schaltet ihre
    Komfortschaltung aus. Eine Taste lässt sich nicht ausschalten und bleibt deshalb aus dem
    Spiel. Liefert, was nicht ging."""
    e = GebaeudeEinstellungen.laden()
    name = (benutzer.get_full_name() or benutzer.get_username()) if benutzer else "unbekannt"
    wer, fehler = f"Alle Räume absenken ({name})", []
    for raum in raeume(e):
        auftraege = [(g, "setzen") for g in raum.heizkoerper]
        auftraege += [(g, "aus") for g in raum.schalter if g.art != Geraet.Art.TASTE]
        for g, aktion in auftraege:
            try:
                ablauf.schalten(g, aktion, wer, grad=e.absenk_grad if aktion == "setzen" else None)
            except ablauf.GebaeudeFehler as f:
                fehler.append(f"{g.name}: {f}")
    return fehler
