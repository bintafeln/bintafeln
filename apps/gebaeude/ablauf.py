"""Regeln des Moduls Gebäude (ADR 0212). Ansichten rufen nur diese Funktionen."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.gebaeude.models import (
    Abschnitt,
    Auftrag,
    BatteriePush,
    BatterieRuhe,
    GebaeudeEinstellungen,
    Geraet,
)

STILL_NACH = dt.timedelta(minutes=5)  # so lange ohne Meldung gilt die Verbindung als gestört
SCHRANKE_OFFEN = dt.timedelta(minutes=1)  # so lange zeigt die Seite „Schranke“ sie offen
AUFTRAG_GILT = dt.timedelta(minutes=10)  # danach wird ein nicht abgeholter Auftrag verworfen
SCHRITT = Decimal("0.5")  # so viel Grad je Klick
GRAD_VON, GRAD_BIS = Decimal("5"), Decimal("30")
OPTIONEN_HOECHSTENS, OPTION_LAENGE = 200, 100  # Einträge einer gemeldeten Auswahl
TRENNER = " - "  # so trennt die Türfreigabe in Home Assistant Rufnummer und Name
HOECHSTENS = 300  # so viele Geräte nimmt eine Meldung höchstens
BATTERIE_MITTEL, BATTERIE_GUT = Decimal(30), Decimal(70)  # ab hier orange bzw. grün
FENSTER_KLASSEN = {"window", "door", "opening", "garage_door"}
AKTIONEN = {
    Geraet.Art.HEIZUNG: ("waermer", "kaelter", "setzen", "an", "aus"),
    Geraet.Art.LICHT: ("an", "aus"),
    Geraet.Art.TASTE: ("druecken",),
}
# Was Home Assistant ausführen darf: je Bereich der Kennung (der Teil vor dem Punkt) die Dienste.
# Daraus entsteht die Schutzbedingung in der Konfiguration für Home Assistant – es prüft jeden
# Auftrag selbst und führt nichts anderes aus. Wer in ``schalten()`` einen neuen Dienst erzeugt,
# trägt ihn hier ein (ein Test prüft das) und sagt den Tafeln, dass sie die Konfiguration neu
# herunterladen müssen.
_AN_AUS = ("homeassistant.turn_on", "homeassistant.turn_off")
DIENSTE = {
    "climate": (*_AN_AUS, "climate.turn_on", "climate.turn_off", "climate.set_temperature"),
    "light": (*_AN_AUS, "light.turn_on", "light.turn_off"),
    "switch": (*_AN_AUS, "switch.turn_on", "switch.turn_off"),
    "input_boolean": _AN_AUS,  # Schalter, die nur in Home Assistant leben, z. B. Komfortschaltung
    "button": ("button.press",),  # Tasten (Schranke, Tor) und die Tasten der Türfreigabe
    "text": ("text.set_value",),  # Türfreigabe: Rufnummer und Name eintragen
    "select": ("select.select_option",),  # Türfreigabe: Eintrag zum Entfernen wählen
}


def dienste_text() -> str:
    """``DIENSTE`` so, wie die Vorlagensprache von Home Assistant sie liest: {'bereich': [...]}."""
    return repr({bereich: list(dienste) for bereich, dienste in DIENSTE.items()})


class GebaeudeFehler(ValueError):
    """Verständliche Meldung für die Oberfläche."""


# --- Schlüssel ------------------------------------------------------------------------------


def _hash(schluessel: str) -> str:
    return hashlib.sha256(schluessel.encode()).hexdigest()


def schluessel_neu() -> str:
    """Erzeugt einen neuen Schlüssel für Home Assistant; der alte gilt sofort nicht mehr.
    Zurück kommt der Schlüssel im Klartext – er wird nur dieses eine Mal gezeigt."""
    schluessel = secrets.token_urlsafe(32)
    e = GebaeudeEinstellungen.laden()
    e.schluessel_hash, e.schluessel_vom = _hash(schluessel), timezone.now()
    e.save()
    return schluessel


def schluessel_sperren() -> None:
    e = GebaeudeEinstellungen.laden()
    e.schluessel_hash, e.schluessel_vom = "", None
    e.save()


def schluessel_gilt(schluessel: str) -> bool:
    erwartet = GebaeudeEinstellungen.laden().schluessel_hash
    return bool(erwartet and schluessel) and hmac.compare_digest(_hash(schluessel), erwartet)


# --- Melden (Home Assistant → bintafeln) ----------------------------------------------------


def _zahl(wert) -> str | None:
    try:
        return f"{Decimal(str(wert)):.1f}" if wert not in (None, "") else None
    except (InvalidOperation, ValueError):
        return None


def _optionen(wert) -> list[str] | None:
    """Die Einträge einer Auswahl, wie Home Assistant sie meldet – nur als Liste aus kurzen
    Texten, sonst gar nicht."""
    if not isinstance(wert, list) or len(wert) > OPTIONEN_HOECHSTENS:
        return None
    if not all(isinstance(o, str) and len(o) <= OPTION_LAENGE for o in wert):
        return None
    return wert


def art_raten(kennung: str, klasse: str, einheit: str) -> str:
    """Vorschlag für die Art eines neuen Geräts aus dem, was Home Assistant dazu sagt."""
    bereich = kennung.split(".", 1)[0]
    if bereich == "climate":
        return Geraet.Art.HEIZUNG
    if bereich == "binary_sensor" and klasse in FENSTER_KLASSEN:
        return Geraet.Art.FENSTER
    if bereich in ("light", "switch", "input_boolean"):
        return Geraet.Art.LICHT
    if bereich == "button":
        return Geraet.Art.TASTE
    if klasse == "battery":  # vor Strom und Sonstigem: gemeldet wird der Ladestand in Prozent
        return Geraet.Art.BATTERIE
    if einheit in ("W", "kW", "Wh", "kWh") or klasse in ("power", "energy"):
        return Geraet.Art.STROM
    return Geraet.Art.SONSTIGES


def melden(zeilen: list) -> list[dict]:
    """Nimmt die gemeldeten Zustände und liefert, was zu schalten ist. Unbekannte Geräte werden
    angelegt (noch nicht sichtbar); Name und Einstellungen vorhandener bleiben, wie die Tafel sie
    gesetzt hat."""
    jetzt = timezone.now()
    gedrueckt = []  # Schranken-Tasten, die seit dem letzten Melden gedrückt wurden (ADR 0257)
    for z in zeilen[:HOECHSTENS]:
        if not isinstance(z, dict):
            continue
        kennung = str(z.get("id") or "")[:255]
        if "." not in kennung:
            continue
        klasse, einheit = str(z.get("klasse") or ""), str(z.get("einheit") or "")[:20]
        werte = {"ist": _zahl(z.get("ist")), "soll": _zahl(z.get("soll")), "einheit": einheit}
        if klasse in FENSTER_KLASSEN:  # Fenster oder Tür – für das Bild auf der Fensterseite
            werte["klasse"] = klasse
        optionen = _optionen(z.get("optionen"))
        if optionen is not None:
            werte["optionen"] = optionen
        geraet, neu = Geraet.objects.get_or_create(kennung=kennung, defaults={
            "name": str(z.get("name") or kennung)[:100],
            "art": art_raten(kennung, klasse, einheit),
        })  # fmt: skip
        zustand = str(z.get("zustand") or "")[:100]
        felder = {"zustand": zustand, "werte": werte, "gemeldet_am": jetzt}
        if zustand != geraet.zustand:  # z. B. Fenster auf oder zu: Zeit der letzten Änderung
            felder["geaendert_am"] = jetzt
            zeit = _neu_gedrueckt(geraet, zustand, jetzt) if not neu else None
            if zeit:
                gedrueckt.append((geraet, zeit))
        Geraet.objects.filter(pk=geraet.pk).update(**felder)  # ohne Protokoll: ändert sich laufend
    GebaeudeEinstellungen.objects.filter(pk=GebaeudeEinstellungen.EINZIGE_ID).update(
        letzter_kontakt=jetzt
    )
    for geraet, zeit in gedrueckt:
        _anruf_festhalten(geraet, zeit)
    batterien_pruefen()
    from apps.gebaeude import energie

    energie.erfassen(jetzt)  # Stromzähler: Leistung und Verbrauch festhalten (ADR 0232)
    from apps.gebaeude import temperatur

    temperatur.erfassen(jetzt)  # Heizungen: Temperaturen für den Verlauf festhalten
    from apps.gebaeude import vorheizen

    vorheizen.pruefen(jetzt)  # Raum vorheizen: fällige Aufträge anlegen (ADR 0252)
    with transaction.atomic():
        offen = list(Auftrag.objects.select_for_update().filter(
            Q(geraet__schaltbar=True) | Q(tuer=True, geraet_id__in=tuer_geraete()),
            abgeholt_am__isnull=True, angelegt_am__gte=jetzt - AUFTRAG_GILT,
        ).select_related("geraet").order_by("angelegt_am", "pk"))  # fmt: skip
        Auftrag.objects.filter(pk__in=[a.pk for a in offen]).update(abgeholt_am=jetzt)
    return [{"nr": a.pk, "dienst": a.dienst, "ziel": a.geraet.kennung, "daten": a.daten}
            for a in offen]  # fmt: skip


# --- Öffnungen der Schranke außerhalb von bintafeln (ADR 0257) -------------------------------

# Eine Taste in Home Assistant meldet als Zustand die Zeit, zu der sie zuletzt gedrückt wurde.
# Ändert sie sich, ohne dass bintafeln kurz davor einen Auftrag dafür abgegeben hat, hat Home
# Assistant selbst gedrückt – meist die Türfreigabe bei einem Anruf.
ANRUF_ALTER = dt.timedelta(minutes=10)  # ältere Zeiten (z. B. nach einem Neustart) nicht zählen
EIGENER_VORLAUF = dt.timedelta(minutes=3)  # so lange nach dem Abholen gilt ein Drücken als eigenes


def _zeit(zustand: str) -> dt.datetime | None:
    try:
        zeit = parse_datetime(zustand or "")
    except ValueError:
        return None
    return zeit if zeit and timezone.is_aware(zeit) else None


def _neu_gedrueckt(geraet: Geraet, zustand: str, jetzt: dt.datetime) -> dt.datetime | None:
    """Zeit des Drückens, wenn die Schranken-Taste seit dem letzten Melden gedrückt wurde."""
    if geraet.art != Geraet.Art.TASTE or geraet.schalterseite != Geraet.Schalterseite.SCHRANKE:
        return None
    alt, neu = _zeit(geraet.zustand), _zeit(zustand)
    if alt is None or neu is None or neu <= alt or jetzt - neu > ANRUF_ALTER:
        return None
    return neu


def _anrufer() -> str:
    """Wer zuletzt angerufen hat: Name aus der Liste der Türfreigabe, sonst die letzten vier
    Ziffern; leer, wenn Home Assistant keine anrufende Nummer meldet."""
    e = GebaeudeEinstellungen.objects.select_related("tuer_anrufer", "tuer_liste").get_or_create(
        pk=GebaeudeEinstellungen.EINZIGE_ID
    )[0]
    wert = _gemeldet(e.tuer_anrufer).strip()
    if not wert:
        return ""
    nummer = re.sub(r"[\s\-/]", "", wert)
    if not _nur_nummer(nummer):
        return name_bereinigen(wert)
    for option in _optionen((e.tuer_liste.werte if e.tuer_liste else {}).get("optionen")) or []:
        eintrag, trenner, name = option.partition(TRENNER)
        if trenner and re.sub(r"[\s\-/]", "", eintrag) == nummer and name.strip():
            return name_bereinigen(name)
    return _gekuerzt(nummer)


def _anruf_festhalten(geraet: Geraet, zeit: dt.datetime) -> Auftrag | None:
    """Hält ein Drücken außerhalb von bintafeln als Öffnung fest – nicht, wenn bintafeln kurz davor
    selbst einen Auftrag für diese Taste abgegeben hat."""
    eigen = Auftrag.objects.filter(
        geraet=geraet, tuer=False, anruf=False,
        abgeholt_am__gte=zeit - EIGENER_VORLAUF, abgeholt_am__lte=zeit + dt.timedelta(minutes=1),
    ).exists()  # fmt: skip
    if eigen or Auftrag.objects.filter(geraet=geraet, anruf=True, abgeholt_am=zeit).exists():
        return None
    wer = _anrufer()
    von = f"{wer} (Anruf)" if wer else "per Anruf oder in Home Assistant"
    a = Auftrag.objects.create(geraet=geraet, dienst="button.press", text=f"{geraet.name}: "
                               f"geöffnet {von}"[:120], von=von[:150], abgeholt_am=zeit,
                               anruf=True)  # fmt: skip
    Auftrag.objects.filter(pk=a.pk).update(angelegt_am=zeit)
    a.angelegt_am = zeit
    return a


# --- Schalten (bintafeln → Home Assistant, beim nächsten Melden) ------------------------------


def grad_lesen(eingabe) -> Decimal:
    """Eine gewünschte Temperatur: 5 bis 30 °C in halben Graden, Komma oder Punkt."""
    try:
        grad = Decimal(str(eingabe).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise GebaeudeFehler("Bitte eine Temperatur als Zahl eingeben, z. B. 20,5.") from None
    if not grad.is_finite() or not GRAD_VON <= grad <= GRAD_BIS:
        raise GebaeudeFehler(f"Erlaubt sind {GRAD_VON} bis {GRAD_BIS} °C.")
    if grad % SCHRITT:
        raise GebaeudeFehler("Bitte in halben Graden, z. B. 20 oder 20,5.")
    return grad


def _grad_text(grad: Decimal) -> str:
    return f"{grad:.1f}".replace(".", ",")


def schalten(geraet: Geraet, aktion: str, wer: str, grad=None) -> Auftrag:
    """Legt einen Schaltauftrag an. Erlaubt ist nur, was die Tafel freigegeben hat und was zur
    Art des Geräts passt – nie ein frei gewählter Dienst. ``grad`` nur bei „setzen“."""
    if not (geraet.anzeigen and geraet.schaltbar):
        raise GebaeudeFehler("Dieses Gerät ist nicht zum Schalten freigegeben.")
    if aktion not in AKTIONEN.get(geraet.art, ()):
        raise GebaeudeFehler("Das lässt sich bei diesem Gerät nicht schalten.")
    daten: dict = {}
    if aktion == "druecken":
        if not geraet.kennung.startswith("button."):
            raise GebaeudeFehler("Drücken lässt sich nur eine Taste aus Home Assistant.")
        dienst, text = "button.press", f"{geraet.name} gedrückt"
    elif aktion in ("waermer", "kaelter"):
        # vom zuletzt gewünschten Wert aus, auch wenn Home Assistant ihn noch nicht bestätigt hat
        frisch = timezone.now() - AUFTRAG_GILT
        letzter = geraet.auftraege.filter(dienst="climate.set_temperature",
                                          angelegt_am__gte=frisch).first()  # fmt: skip
        soll = (letzter.daten.get("temperature") if letzter else None) or geraet.werte.get("soll")
        if soll is None:
            raise GebaeudeFehler("Die Solltemperatur dieser Heizung ist nicht bekannt.")
        neu = Decimal(str(soll)) + (SCHRITT if aktion == "waermer" else -SCHRITT)
        neu = min(max(neu, GRAD_VON), GRAD_BIS)
        dienst, daten = "climate.set_temperature", {"temperature": float(neu)}
        text = f"{geraet.name} auf {_grad_text(neu)} °C"
    elif aktion == "setzen":
        neu = grad_lesen(grad)
        dienst, daten = "climate.set_temperature", {"temperature": float(neu)}
        text = f"{geraet.name} auf {_grad_text(neu)} °C"
    else:
        bereich = "climate" if geraet.art == Geraet.Art.HEIZUNG else "homeassistant"
        dienst = f"{bereich}.turn_{'on' if aktion == 'an' else 'off'}"
        text = f"{geraet.name} {'an' if aktion == 'an' else 'aus'}"
    return Auftrag.objects.create(geraet=geraet, dienst=dienst, daten=daten, text=text[:120],
                                  von=wer[:150])  # fmt: skip


# --- Anzeige --------------------------------------------------------------------------------


def verbunden() -> bool | None:
    """True/False, ob Home Assistant sich vor Kurzem gemeldet hat; None = noch nie."""
    kontakt = GebaeudeEinstellungen.laden().letzter_kontakt
    return None if kontakt is None else timezone.now() - kontakt < STILL_NACH


def sichtbare(nur_fenster: bool = False):
    geraete = Geraet.objects.filter(anzeigen=True)
    return geraete.filter(art=Geraet.Art.FENSTER) if nur_fenster else geraete


def offene_fenster() -> list[Geraet]:
    return [g for g in sichtbare(nur_fenster=True) if g.offen]


def batterie_stand(zustand) -> tuple[int | None, str]:
    """Ladestand in Prozent (0–100) und die Stufe für die Farbe: unter 30 „niedrig“, bis 69
    „mittel“, ab 70 „gut“. Meldet Home Assistant keine Zahl, gilt der Stand als „unbekannt“."""
    try:
        wert = Decimal(str(zustand).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None, "unbekannt"
    if not wert.is_finite():
        return None, "unbekannt"
    prozent = int(min(max(wert, Decimal(0)), Decimal(100)).to_integral_value(ROUND_HALF_UP))
    stufe = "niedrig" if wert < BATTERIE_MITTEL else "mittel" if wert < BATTERIE_GUT else "gut"
    return prozent, stufe


def _batterie_werte(g: Geraet, grenze: int) -> Geraet:
    g.prozent, g.stufe = batterie_stand(g.zustand)
    if _tief(g.prozent, grenze):
        g.stufe = "kritisch"
    return g


def batterien(schwaechste_zuerst: bool = False) -> list[Block]:
    """Die Batterien für die Seite, angeordnet wie eingerichtet (``aufbau()``). Mit
    ``schwaechste_zuerst`` eine einzige Liste, die schwächste oben – ohne Wert ganz oben, denn
    eine Batterie, die nichts mehr meldet, ist vielleicht schon leer."""
    grenze = GebaeudeEinstellungen.laden().warnen_unter
    geraete = [_batterie_werte(g, grenze) for g in seiten_geraete(Abschnitt.Seite.BATTERIEN)]
    if schwaechste_zuerst:
        geraete.sort(key=lambda g: (g.prozent is not None, g.prozent or 0, g.name.lower()))
        return [Block(Abschnitt.Art.GRUPPE, "Schwächste zuerst", Abschnitt.Breite.VOLL, geraete)]
    return aufbau(Abschnitt.Seite.BATTERIEN, geraete)


# --- Fenster und Türen als Bilder (ADR 0228) ---------------------------------------------------

TUER_KLASSEN = {"door", "garage_door"}


def fenster_stand(g: Geraet) -> Geraet:
    """Setzt ``g.stand`` („offen“, „zu“, „unbekannt“) und ``g.tuer`` für das Bild."""
    g.stand = "unbekannt" if g.unbekannt else "offen" if g.offen else "zu"
    g.tuer = (g.werte or {}).get("klasse") in TUER_KLASSEN
    return g


def fenster() -> list[Block]:
    """Alle Fenster und Türen für die Fensterseite, angeordnet wie eingerichtet."""
    geraete = [fenster_stand(g) for g in seiten_geraete(Abschnitt.Seite.FENSTER)]
    return aufbau(Abschnitt.Seite.FENSTER, geraete)


# --- Heizung (ADR 0229) -----------------------------------------------------------------------


@dataclass
class Vorgabe:
    name: str
    grad: Decimal

    @property
    def text(self) -> str:
        return _grad_text(self.grad)

    @property
    def wert(self) -> str:
        return f"{self.grad:.1f}"


def vorgaben_lesen(text: str) -> list[Vorgabe]:
    """„Nacht 16; Normal 20,5“ → Vorgaben. Wirft ``GebaeudeFehler`` mit dem fehlerhaften Teil."""
    ergebnis = []
    for teil in (t.strip() for t in str(text or "").split(";")):
        if not teil:
            continue
        name, _, zahl = teil.rpartition(" ")
        try:
            grad = grad_lesen(zahl)
        except GebaeudeFehler as fehler:
            raise GebaeudeFehler(f"„{teil}“: {fehler}") from None
        ergebnis.append(Vorgabe(name.strip()[:30] or f"{_grad_text(grad)} °C", grad))
    if len(ergebnis) > 8:
        raise GebaeudeFehler("Höchstens acht Vorgaben.")
    return ergebnis


def vorgaben() -> list[Vorgabe]:
    try:
        return vorgaben_lesen(GebaeudeEinstellungen.laden().heizung_vorgaben)
    except GebaeudeFehler:
        return []


def rueckmeldung(geraete) -> None:
    """Setzt je Gerät ``g.auftrag`` (der jüngste Auftrag der letzten Minuten) und
    ``g.rueckmeldung``: „wartet“ – Home Assistant hat ihn noch nicht abgeholt; „unterwegs“ –
    abgeholt, aber noch kein neuer Stand gemeldet (die Meldung beim Abholen zeigt noch den
    alten); sonst leer = bestätigt."""
    juengste = {}
    for a in Auftrag.objects.filter(geraet__in=geraete, tuer=False,
                                    angelegt_am__gte=timezone.now() - AUFTRAG_GILT
                                    ).order_by("angelegt_am", "pk"):  # fmt: skip
        juengste[a.geraet_id] = a
    for g in geraete:
        a = g.auftrag = juengste.get(g.pk)
        if a is None:
            g.rueckmeldung = ""
        elif a.abgeholt_am is None:
            g.rueckmeldung = "wartet"
        elif g.gemeldet_am is None or g.gemeldet_am <= a.abgeholt_am:
            g.rueckmeldung = "unterwegs"
        else:
            g.rueckmeldung = ""


def heizung() -> list[Block]:
    """Heizkörper und zugehörige Schalter (z. B. Komfortschaltung) für die Seite „Heizung“,
    angeordnet wie eingerichtet, mit der Rückmeldung zum letzten Schalten."""
    geraete = seiten_geraete(Abschnitt.Seite.HEIZUNG)
    rueckmeldung(geraete)
    for g in geraete:
        sollwert(g)
        g.ist_prozent = _auf_skala(g.werte.get("ist"))
        g.soll_prozent = _auf_skala(g.soll)
    return aufbau(Abschnitt.Seite.HEIZUNG, geraete)


def _grad_oder_none(wert) -> Decimal | None:
    try:
        grad = Decimal(str(wert))
    except (InvalidOperation, ValueError):
        return None
    return grad if grad.is_finite() else None


def sollwert(g) -> None:
    """Gewünschte Temperatur für die Anzeige (nach ``rueckmeldung()``): ``g.soll`` als Text
    „15.5“ und ``g.soll_stand``. Ist der jüngste Auftrag eine Temperatur, die Home Assistant noch
    nicht bestätigt hat, steht schon der neue Wert da – „offen“ (rot); sonst der gemeldete Wert,
    also der, den Home Assistant bestätigt hat – „bestaetigt“ (grün); ohne Wert leer."""
    a = g.auftrag
    neu = a.daten.get("temperature") if a and a.dienst == "climate.set_temperature" else None
    if neu is not None and g.rueckmeldung in ("wartet", "unterwegs"):
        grad, g.soll_stand = _grad_oder_none(neu), "offen"
    else:
        grad = _grad_oder_none(g.werte.get("soll"))
        g.soll_stand = "bestaetigt" if grad is not None else ""
    g.soll = f"{grad:.1f}" if grad is not None else None


def schalter(benutzer) -> list[Block]:
    """Schalter für die Seite „Kundenmonitore“ (ADR 0230) mit Rückmeldung. Hat ein Schalter
    einen Monitor (``Geraet.bildschirm``), steht er als ``g.bildschirm_vorschau`` daran – oder als
    ``g.bildschirm_gesperrt``, wenn ``benutzer`` das Recht für die Vorschau nicht hat."""
    from apps.core import module
    from apps.konten import rollen

    geraete = seiten_geraete(Abschnitt.Seite.SCHALTER)
    rueckmeldung(geraete)
    monitore = {b.kennung: b for b in module.bildschirme()} if any(
        g.bildschirm for g in geraete) else {}  # fmt: skip
    for g in geraete:
        b = monitore.get(g.bildschirm)
        frei = b is not None and rollen.hat_recht(benutzer, b.recht)
        g.bildschirm_vorschau = b if frei else None
        g.bildschirm_gesperrt = b if b is not None and not frei else None
    return aufbau(Abschnitt.Seite.SCHALTER, geraete)


def schranke_eingerichtet() -> bool:
    """Die Seite „Schranke“ gibt es, sobald eine angezeigte Taste dorthin gelegt ist."""
    return sichtbare().filter(art=Geraet.Art.TASTE,
                              schalterseite=Geraet.Schalterseite.SCHRANKE).exists()  # fmt: skip


def schranke() -> list[Block]:
    """Tasten für die Seite „Schranke“ (ADR 0244) mit der Rückmeldung zum letzten Öffnen:
    ``g.schranke`` ist „zu“, „oeffnet“ (Auftrag wartet auf Home Assistant) oder „offen“
    (Home Assistant hat den Auftrag vor höchstens ``SCHRANKE_OFFEN`` abgeholt und gedrückt).
    Ob die Schranke wirklich offen steht, meldet die Taste nicht – das Bild zeigt nur, was
    bintafeln ausgelöst hat."""
    geraete = seiten_geraete(Abschnitt.Seite.SCHRANKE)
    rueckmeldung(geraete)
    jetzt = timezone.now()
    for g in geraete:
        a = g.auftrag
        if a is None:
            g.schranke = "zu"
        elif a.abgeholt_am is None:
            g.schranke = "oeffnet"
        elif jetzt - a.abgeholt_am <= SCHRANKE_OFFEN:
            g.schranke = "offen"
        else:
            g.schranke = "zu"
    return aufbau(Abschnitt.Seite.SCHRANKE, geraete)


PROTOKOLL_ANZAHL = (25, 50, 100, 250, 500)  # Auswahl „letzte Öffnungen“; Aufträge bleiben 90 Tage
PROTOKOLL_VORGABE = 50  # so viele stehen da, solange nichts gewählt ist


def schranke_protokoll(geraete, anzahl: int) -> list[Auftrag]:
    """Die letzten ``anzahl`` Öffnungen der Schranken auf der Seite – wer, wann, ob Home Assistant
    sie ausgeführt hat (neueste zuerst). Setzt an jedem Gerät ``g.zuletzt`` (die letzte Öffnung,
    auch wenn die Schranke längst wieder zu ist). Älter als 90 Tage löscht ``fristen()``."""
    for g in geraete:
        g.zuletzt = Auftrag.objects.filter(geraet=g, tuer=False).first()
    return list(Auftrag.objects.filter(geraet__in=geraete, tuer=False)
                .select_related("geraet")[:anzahl])  # fmt: skip


def _auf_skala(wert) -> int | None:
    """Stelle einer Temperatur auf der Skala von GRAD_VON bis GRAD_BIS in Prozent."""
    try:
        grad = Decimal(str(wert))
    except (InvalidOperation, ValueError):
        return None
    if not grad.is_finite():
        return None
    anteil = (min(max(grad, GRAD_VON), GRAD_BIS) - GRAD_VON) / (GRAD_BIS - GRAD_VON)
    return int((anteil * 100).to_integral_value(ROUND_HALF_UP))


# --- Seiten anordnen: Überschriften und Gruppen (ADR 0220) ----------------------------------
# Jede Seite des Moduls zeigt ihre Kacheln in Abschnitten: Überschriften (über die ganze Breite)
# und Gruppen (schmal, halb, ganz) mit Kacheln. Solange die Tafel nichts eingerichtet hat,
# ist jeder Raum eine Gruppe. Wer zum ersten Mal anordnet, bekommt die Räume als Gruppen.

OHNE_GRUPPE = "Weitere"


@dataclass
class Block:
    art: str  # Abschnitt.Art
    titel: str
    breite: str  # Abschnitt.Breite
    geraete: list
    abschnitt: Abschnitt | None = None

    @property
    def ueberschrift(self) -> bool:
        return self.art == Abschnitt.Art.UEBERSCHRIFT

    @property
    def frei(self) -> bool:
        """Leerer Platz ohne Kacheln, damit die Seite übersichtlicher gegliedert ist."""
        return self.art == Abschnitt.Art.FREI


def seiten_geraete(seite: str) -> list[Geraet]:
    """Die Geräte, die auf ``seite`` stehen."""
    arten = {
        Abschnitt.Seite.BATTERIEN: [Geraet.Art.BATTERIE],
        Abschnitt.Seite.FENSTER: [Geraet.Art.FENSTER],
        Abschnitt.Seite.HEIZUNG: [Geraet.Art.HEIZUNG],
        Abschnitt.Seite.SCHALTER: [],
        Abschnitt.Seite.SCHRANKE: [],
    }[seite]
    bedingung = Q(art__in=arten)
    if seite == Abschnitt.Seite.HEIZUNG:  # dazu Schalter wie die Komfortschaltung und Tasten
        bedingung |= Q(
            art__in=[Geraet.Art.LICHT, Geraet.Art.TASTE], schalterseite=Geraet.Schalterseite.HEIZUNG
        )
    if seite == Abschnitt.Seite.SCHALTER:  # nur Schalter, die die Tafel dorthin gelegt hat
        bedingung |= Q(art=Geraet.Art.LICHT, schalterseite=Geraet.Schalterseite.SCHALTER)
    if seite == Abschnitt.Seite.SCHRANKE:  # Tasten wie der Schrankenöffner (ADR 0244)
        bedingung |= Q(art=Geraet.Art.TASTE, schalterseite=Geraet.Schalterseite.SCHRANKE)
    return list(sichtbare().filter(bedingung))


def _sortiert(geraete) -> list[Geraet]:
    return sorted(geraete, key=lambda g: (g.reihenfolge, g.name.lower(), g.pk))


def _nach_raeumen(geraete) -> list[Block]:
    raeume: dict[str, list[Geraet]] = {}
    for g in sorted(geraete, key=lambda g: (not g.raum, g.raum.lower())):
        raeume.setdefault(g.raum or "Ohne Raum", []).append(g)
    return [Block(Abschnitt.Art.GRUPPE, raum, Abschnitt.Breite.VOLL, _sortiert(liste))
            for raum, liste in raeume.items()]  # fmt: skip


def aufbau(seite: str, geraete: list[Geraet]) -> list[Block]:
    """Die Abschnitte einer Seite mit ihren Geräten. Ohne eingerichtete Abschnitte je Raum eine
    Gruppe; Geräte ohne Gruppe (z. B. neu gemeldete) am Ende unter „Weitere“."""
    abschnitte = list(Abschnitt.objects.filter(seite=seite))
    if not abschnitte:
        return _nach_raeumen(geraete)
    je = {a.pk: [] for a in abschnitte}
    weitere = []
    for g in geraete:
        je.get(g.abschnitt_id, weitere).append(g)
    bloecke = [Block(a.art, a.titel, a.breite, _sortiert(je[a.pk]), a) for a in abschnitte]
    if weitere:
        bloecke.append(Block(Abschnitt.Art.GRUPPE, OHNE_GRUPPE, Abschnitt.Breite.VOLL,
                             _sortiert(weitere)))  # fmt: skip
    return bloecke


@transaction.atomic
def anordnen_beginnen(seite: str) -> None:
    """Beim ersten Anordnen werden die Räume zu Gruppen, damit nichts verloren geht."""
    if Abschnitt.objects.filter(seite=seite).exists():
        return
    for stelle, block in enumerate(_nach_raeumen(seiten_geraete(seite)), start=1):
        a = Abschnitt.objects.create(seite=seite, titel=block.titel, reihenfolge=stelle * 10)
        Geraet.objects.filter(pk__in=[g.pk for g in block.geraete]).update(abschnitt=a)


def abschnitt_neu(seite: str, art: str) -> Abschnitt:
    """Neue Überschrift, Gruppe oder neuer freier Platz am Ende der Seite."""
    letzte = Abschnitt.objects.filter(seite=seite).order_by("-reihenfolge").first()
    titel = {Abschnitt.Art.UEBERSCHRIFT: "Neue Überschrift", Abschnitt.Art.FREI: ""}.get(
        art, "Neue Gruppe"
    )
    stelle = (letzte.reihenfolge if letzte else 0) + 10
    return Abschnitt.objects.create(seite=seite, art=art, titel=titel, reihenfolge=stelle)


@transaction.atomic
def anordnung_speichern(seite: str, bloecke: list) -> None:
    """Speichert, was auf der Seite „Anordnen“ zu sehen ist: Reihenfolge, Titel und Breite der
    Abschnitte und welche Geräte in welcher Gruppe in welcher Folge stehen. ``bloecke``: Liste
    von ``{"id": pk oder None (für „Weitere“), "titel", "breite", "geraete": [pk, …]}``. Fremdes
    (andere Seite, unbekannte Geräte) wird übergangen."""
    abschnitte = Abschnitt.objects.filter(seite=seite).in_bulk()
    geraete = {g.pk: g for g in seiten_geraete(seite)}
    breiten = set(Abschnitt.Breite.values)
    stelle = 0
    for block in bloecke if isinstance(bloecke, list) else []:
        if not isinstance(block, dict):
            continue
        a = abschnitte.get(block.get("id")) if isinstance(block.get("id"), int) else None
        if a is not None:
            stelle += 10
            a.reihenfolge = stelle
            if a.art != Abschnitt.Art.FREI:
                a.titel = str(block.get("titel", a.titel))[:80].strip()
            if block.get("breite") in breiten:
                a.breite = block["breite"]
            a.save()
        if a is not None and a.art in (Abschnitt.Art.UEBERSCHRIFT, Abschnitt.Art.FREI):
            continue
        for nr, pk in enumerate(block.get("geraete") or [], start=1):
            g = geraete.pop(pk, None) if isinstance(pk, int) else None
            if g is not None:
                g.abschnitt, g.reihenfolge = a, nr * 10
                g.save(update_fields=["abschnitt", "reihenfolge"])


# --- Batteriewarnung (ADR 0219) ---------------------------------------------------------------


@dataclass
class Warnung:
    geraet: Geraet
    art: str  # BatterieRuhe.Art
    prozent: int | None

    @property
    def schluessel(self) -> str:
        return f"{self.geraet.pk}-{self.art}"

    @property
    def stumm(self) -> bool:
        return self.art == BatterieRuhe.Art.STUMM


def _tief(prozent: int | None, grenze: int) -> bool:
    return prozent is not None and prozent < grenze


def batterien_pruefen() -> None:
    """Merkt sich nach jeder Meldung, welche Batterie unter die Grenze gefallen ist. Meldet sie
    danach keine Zahl mehr, bleibt das stehen (dann kommt die Warnung „liefert keinen Wert mehr“).
    Liegt sie wieder darüber, ist alles vergessen – auch die Ruhe nach „Gelesen“."""
    grenze = GebaeudeEinstellungen.laden().warnen_unter
    jetzt = timezone.now()
    for g in Geraet.objects.filter(art=Geraet.Art.BATTERIE):
        prozent, _ = batterie_stand(g.zustand)
        if _tief(prozent, grenze) and g.batterie_tief_seit is None:
            Geraet.objects.filter(pk=g.pk).update(batterie_tief_seit=jetzt)
        elif prozent is not None and not _tief(prozent, grenze) and g.batterie_tief_seit:
            Geraet.objects.filter(pk=g.pk).update(batterie_tief_seit=None)
            BatterieRuhe.objects.filter(geraet=g).delete()
            BatteriePush.objects.filter(geraet=g).delete()
    batterie_push()


def _warnung_text(w: Warnung, grenze: int) -> str:
    ort = f" ({w.geraet.raum})" if w.geraet.raum else ""
    if w.stumm:
        return (f"{w.geraet.name}{ort}: war unter {grenze} % und liefert jetzt keinen Wert mehr – "
                "bitte kontrollieren")  # fmt: skip
    return f"{w.geraet.name}{ort}: nur noch {w.prozent} %"


def batterie_push() -> None:
    """Push aufs Handy, sobald die Eule für jemanden (wieder) erscheint – je Warnung einmal; nach
    „Gelesen“ und abgelaufener Ruhe erneut. Nur an Konten mit dem Recht, die Nachrichten auf
    einem Gerät eingeschaltet haben."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    from apps.core import push
    from apps.konten import rollen

    if not batterie_warnungen():
        return
    grenze = GebaeudeEinstellungen.laden().warnen_unter
    konten = get_user_model().objects.filter(is_active=True, push_abos__isnull=False).distinct()
    for konto in konten:
        if not rollen.hat_recht(konto, "gebaeude.batterie_warnung"):
            continue
        schon = set(BatteriePush.objects.filter(benutzer=konto).values_list("geraet_id", "art"))
        neu = [w for w in batterie_warnungen(konto) if (w.geraet.pk, w.art) not in schon]
        if not neu:
            continue
        BatteriePush.objects.bulk_create(
            [BatteriePush(geraet=w.geraet, benutzer=konto, art=w.art) for w in neu],
            ignore_conflicts=True,
        )
        titel = "Batterie prüfen" if len(neu) == 1 else f"{len(neu)} Batterien prüfen"
        text = "\n".join(_warnung_text(w, grenze) for w in neu)
        link = reverse("gebaeude:batterien" if rollen.hat_recht(konto, "gebaeude.sehen")
                       else "core:start")  # fmt: skip
        push.nach_speichern(lambda k=konto, t=titel, x=text, li=link: push.an_benutzer(
            k, t, x, li, "batteriewarnung"))  # fmt: skip


def batterie_warnungen(benutzer=None) -> list[Warnung]:
    """Alle Batterien auf der Seite, die unter der Grenze liegen oder danach verstummt sind. Mit
    Benutzer nur die, für die er gerade keine Ruhe hat."""
    grenze = GebaeudeEinstellungen.laden().warnen_unter
    if not grenze:
        return []
    geraete = sichtbare().filter(art=Geraet.Art.BATTERIE, batterie_tief_seit__isnull=False)
    warnungen = []
    for g in sorted(geraete, key=lambda g: (not g.raum, g.raum.lower(), g.reihenfolge,
                                            g.name.lower(), g.pk)):  # fmt: skip
        prozent, _ = batterie_stand(g.zustand)
        if prozent is None:
            warnungen.append(Warnung(g, BatterieRuhe.Art.STUMM, None))
        elif _tief(prozent, grenze):
            warnungen.append(Warnung(g, BatterieRuhe.Art.TIEF, prozent))
    if benutzer is None:
        return warnungen
    ruhe = set(BatterieRuhe.objects.filter(benutzer=benutzer, bis__gt=timezone.now())
               .values_list("geraet_id", "art"))  # fmt: skip
    return [w for w in warnungen if (w.geraet.pk, w.art) not in ruhe]


def batterie_gelesen(benutzer, schluessel: list[str]) -> int:
    """„Gelesen“: Ruhe für die genannten Warnungen, so viele Tage wie eingestellt. Gilt nur für
    Warnungen, die gerade offen sind."""
    tage = GebaeudeEinstellungen.laden().erinnern_nach
    bis = timezone.now() + dt.timedelta(days=tage)
    offen = {w.schluessel: w for w in batterie_warnungen(benutzer)}
    gelesen = [offen[s] for s in schluessel if s in offen]
    for w in gelesen:
        BatterieRuhe.objects.update_or_create(geraet=w.geraet, benutzer=benutzer, art=w.art,
                                              defaults={"bis": bis})  # fmt: skip
        # nach der Ruhe darf wieder eine Push-Nachricht kommen
        BatteriePush.objects.filter(geraet=w.geraet, benutzer=benutzer, art=w.art).delete()
    return len(gelesen)


def wartende() -> dict[int, Auftrag]:
    """Je Gerät der jüngste Auftrag, den Home Assistant noch nicht abgeholt hat."""
    offen = Auftrag.objects.filter(abgeholt_am__isnull=True,
                                   angelegt_am__gte=timezone.now() - AUFTRAG_GILT)  # fmt: skip
    return {a.geraet_id: a for a in offen.order_by("angelegt_am")}


# --- Türfreigabe per Anruf (ADR 0214) -------------------------------------------------------
# Eine Integration in Home Assistant öffnet die Tür, wenn eine gespeicherte Rufnummer anruft.
# bintafeln pflegt nur die Liste: über die Geräte, die die Tafel den Aufgaben zugeordnet hat.


def tuer_geraete() -> list[int]:
    """Die Geräte, die einer Aufgabe der Türfreigabe zugeordnet sind (nur an sie gehen deren
    Aufträge, auch ohne „schaltbar“)."""
    e = GebaeudeEinstellungen.laden()
    return [pk for pk in (getattr(e, f"{feld}_id") for feld in e.TUER_FELDER) if pk]


def tuer_eingerichtet() -> bool:
    e = GebaeudeEinstellungen.laden()
    return all(getattr(e, f"{feld}_id") for feld in e.TUER_NOETIG)


@dataclass
class Tuerfreigabe:
    eintraege: list[dict]  # {"option", "nummer", "name"} – wie Home Assistant sie zuletzt meldete
    status: str
    automatik: bool | None
    ziel: str
    wartend: list[Auftrag]
    gemeldet_am: dt.datetime | None


def _gemeldet(geraet: Geraet | None) -> str:
    return "" if geraet is None or geraet.unbekannt else geraet.zustand


def tuerfreigabe() -> Tuerfreigabe | None:
    """Stand der Türfreigabe für die Seite; None, solange die Aufgaben nicht zugeordnet sind."""
    if not tuer_eingerichtet():
        return None
    e = GebaeudeEinstellungen.objects.select_related(*GebaeudeEinstellungen.TUER_FELDER).get(
        pk=GebaeudeEinstellungen.EINZIGE_ID
    )
    eintraege = []
    for option in _optionen(e.tuer_liste.werte.get("optionen")) or []:
        nummer, trenner, name = option.partition(TRENNER)
        if trenner or _nur_nummer(option):  # Platzhalter wie „Keine Nummern“ sind kein Eintrag
            eintraege.append({"option": option, "nummer": nummer.strip(), "name": name.strip()})
    automatik = e.tuer_automatik
    wartend = Auftrag.objects.filter(tuer=True, abgeholt_am__isnull=True,
                                     angelegt_am__gte=timezone.now() - AUFTRAG_GILT)  # fmt: skip
    return Tuerfreigabe(
        eintraege=eintraege,
        status=_gemeldet(e.tuer_status),
        automatik=None if automatik is None or automatik.unbekannt else automatik.zustand == "on",
        ziel=_gemeldet(e.tuer_ziel),
        wartend=list(wartend.order_by("angelegt_am", "pk")),
        gemeldet_am=e.tuer_liste.gemeldet_am,
    )


def _nur_nummer(text: str) -> bool:
    return bool(re.fullmatch(r"\+?\d{4,20}", text.strip()))


def nummer_pruefen(eingabe: str) -> str:
    """Die Rufnummer so, wie sie gespeichert wird: nur Ziffern, vorn ein „+“ erlaubt; Leerzeichen
    und Bindestriche fallen weg."""
    nummer = re.sub(r"[\s\-]", "", str(eingabe or ""))
    if not re.fullmatch(r"\+?\d{4,20}", nummer):
        raise GebaeudeFehler("Bitte eine Rufnummer aus 4 bis 20 Ziffern eintragen; vorn ist ein "
                             "„+“ erlaubt, z. B. +49 201 555 01 23.")  # fmt: skip
    return nummer


def name_bereinigen(eingabe: str) -> str:
    """Der Name zur Rufnummer: ohne Steuerzeichen, höchstens 50 Zeichen."""
    text = " ".join(str(eingabe or "").split())  # Zeilenumbruch und Tabulator werden Leerzeichen
    return "".join(z for z in text if unicodedata.category(z)[0] != "C").strip()[:50]


def _gekuerzt(nummer: str) -> str:
    """Für die Auftragsliste: nur die letzten vier Ziffern."""
    return "…" + nummer[-4:]


def _tuer_auftraege(schritte: list[tuple[Geraet, str, dict, str]], wer: str) -> list[Auftrag]:
    """Legt die Aufträge einer Aktion zusammen an (eine Transaktion): Home Assistant holt sie
    beim selben Melden und in dieser Reihenfolge ab."""
    with transaction.atomic():
        return [Auftrag.objects.create(geraet=geraet, dienst=dienst, daten=daten, text=text[:120],
                                       von=wer[:150], tuer=True)
                for geraet, dienst, daten, text in schritte]  # fmt: skip


def tuer_hinzufuegen(nummer: str, name: str, wer: str) -> list[Auftrag]:
    """Trägt eine Rufnummer in die Türfreigabe ein: Nummer und Name in die beiden Felder, dann
    die Taste „Nummer speichern“."""
    if not tuer_eingerichtet():
        raise GebaeudeFehler("Die Türfreigabe ist noch nicht eingerichtet.")
    nummer, name = nummer_pruefen(nummer), name_bereinigen(name)
    e, kurz = GebaeudeEinstellungen.laden(), _gekuerzt(nummer)
    return _tuer_auftraege([
        (e.tuer_nummer, "text.set_value", {"value": nummer}, f"Türfreigabe: Rufnummer {kurz}"),
        (e.tuer_name, "text.set_value", {"value": name}, f"Türfreigabe: Name zu {kurz}"),
        (e.tuer_speichern, "button.press", {}, f"Türfreigabe: {kurz} hinzufügen"),
    ], wer)  # fmt: skip


def tuer_entfernen(option: str, wer: str) -> list[Auftrag]:
    """Nimmt eine Rufnummer aus der Türfreigabe: den Eintrag wählen, dann die Taste „Nummer
    entfernen“. Nur, was Home Assistant zuletzt als Eintrag gemeldet hat."""
    stand = tuerfreigabe()
    if stand is None:
        raise GebaeudeFehler("Die Türfreigabe ist noch nicht eingerichtet.")
    if option not in [z["option"] for z in stand.eintraege]:
        raise GebaeudeFehler("Diese Rufnummer steht nicht mehr in der Liste. Bitte die Seite "
                             "neu laden.")  # fmt: skip
    e = GebaeudeEinstellungen.laden()
    kurz = _gekuerzt(option.partition(TRENNER)[0].strip())
    return _tuer_auftraege([
        (e.tuer_liste, "select.select_option", {"option": option}, f"Türfreigabe: {kurz} wählen"),
        (e.tuer_entfernen, "button.press", {}, f"Türfreigabe: {kurz} entfernen"),
    ], wer)  # fmt: skip


def fristen() -> None:
    """Schaltaufträge sind nach 90 Tagen nur noch im Änderungsprotokoll; abgelaufene Ruhe nach
    einer Batteriewarnung braucht niemand mehr."""
    from apps.gebaeude import energie, temperatur

    BatterieRuhe.objects.filter(bis__lt=timezone.now()).delete()
    energie.fristen_anwenden()
    temperatur.fristen_anwenden()
    Auftrag.objects.filter(angelegt_am__lt=timezone.now() - dt.timedelta(days=90)).delete()
