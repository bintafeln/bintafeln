"""Regeln des Moduls Gebäude (ADR 0212). Ansichten rufen nur diese Funktionen."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.gebaeude.models import Auftrag, GebaeudeEinstellungen, Geraet

STILL_NACH = dt.timedelta(minutes=5)  # so lange ohne Meldung gilt die Verbindung als gestört
AUFTRAG_GILT = dt.timedelta(minutes=10)  # danach wird ein nicht abgeholter Auftrag verworfen
AUFTRAEGE_ZEIGEN = dt.timedelta(hours=24)
SCHRITT = Decimal("0.5")  # so viel Grad je Klick
GRAD_VON, GRAD_BIS = Decimal("5"), Decimal("30")
HOECHSTENS = 300  # so viele Geräte nimmt eine Meldung höchstens
BATTERIE_MITTEL, BATTERIE_GUT = Decimal(30), Decimal(70)  # ab hier orange bzw. grün
FENSTER_KLASSEN = {"window", "door", "opening", "garage_door"}
AKTIONEN = {
    Geraet.Art.HEIZUNG: ("waermer", "kaelter", "an", "aus"),
    Geraet.Art.LICHT: ("an", "aus"),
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


def art_raten(kennung: str, klasse: str, einheit: str) -> str:
    """Vorschlag für die Art eines neuen Geräts aus dem, was Home Assistant dazu sagt."""
    bereich = kennung.split(".", 1)[0]
    if bereich == "climate":
        return Geraet.Art.HEIZUNG
    if bereich == "binary_sensor" and klasse in FENSTER_KLASSEN:
        return Geraet.Art.FENSTER
    if bereich in ("light", "switch"):
        return Geraet.Art.LICHT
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
    for z in zeilen[:HOECHSTENS]:
        if not isinstance(z, dict):
            continue
        kennung = str(z.get("id") or "")[:255]
        if "." not in kennung:
            continue
        klasse, einheit = str(z.get("klasse") or ""), str(z.get("einheit") or "")[:20]
        werte = {"ist": _zahl(z.get("ist")), "soll": _zahl(z.get("soll")), "einheit": einheit}
        geraet, neu = Geraet.objects.get_or_create(kennung=kennung, defaults={
            "name": str(z.get("name") or kennung)[:100],
            "art": art_raten(kennung, klasse, einheit),
        })  # fmt: skip
        Geraet.objects.filter(pk=geraet.pk).update(  # ohne Protokoll: ändert sich laufend
            zustand=str(z.get("zustand") or "")[:100], werte=werte, gemeldet_am=jetzt
        )
    GebaeudeEinstellungen.objects.filter(pk=GebaeudeEinstellungen.EINZIGE_ID).update(
        letzter_kontakt=jetzt
    )
    with transaction.atomic():
        offen = list(Auftrag.objects.select_for_update().filter(
            abgeholt_am__isnull=True, angelegt_am__gte=jetzt - AUFTRAG_GILT,
            geraet__schaltbar=True,
        ).select_related("geraet").order_by("angelegt_am", "pk"))  # fmt: skip
        Auftrag.objects.filter(pk__in=[a.pk for a in offen]).update(abgeholt_am=jetzt)
    return [{"nr": a.pk, "dienst": a.dienst, "ziel": a.geraet.kennung, "daten": a.daten}
            for a in offen]  # fmt: skip


# --- Schalten (bintafeln → Home Assistant, beim nächsten Melden) ------------------------------


def schalten(geraet: Geraet, aktion: str, wer: str) -> Auftrag:
    """Legt einen Schaltauftrag an. Erlaubt ist nur, was die Tafel freigegeben hat und was zur
    Art des Geräts passt – nie ein frei gewählter Dienst."""
    if not (geraet.anzeigen and geraet.schaltbar):
        raise GebaeudeFehler("Dieses Gerät ist nicht zum Schalten freigegeben.")
    if aktion not in AKTIONEN.get(geraet.art, ()):
        raise GebaeudeFehler("Das lässt sich bei diesem Gerät nicht schalten.")
    daten: dict = {}
    if aktion in ("waermer", "kaelter"):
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
        text = f"{geraet.name} auf {neu:.1f} °C".replace(".", ",")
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


def batterien() -> list[tuple[str, list[Geraet]]]:
    """Die Batterien für die Seite: je Raum eine Gruppe (ohne Raum am Ende), darin nach
    Reihenfolge und Name. Welche Batterien es gibt, bestimmt allein, was Home Assistant meldet
    und was die Tafel zum Zeigen angehakt hat."""
    gruppen: dict[str, list[Geraet]] = {}
    geraete = sichtbare().filter(art=Geraet.Art.BATTERIE)
    for g in sorted(geraete, key=lambda g: (not g.raum, g.raum.lower(), g.reihenfolge,
                                            g.name.lower(), g.pk)):  # fmt: skip
        g.prozent, g.stufe = batterie_stand(g.zustand)
        gruppen.setdefault(g.raum or "Ohne Raum", []).append(g)
    return list(gruppen.items())


def wartende() -> dict[int, Auftrag]:
    """Je Gerät der jüngste Auftrag, den Home Assistant noch nicht abgeholt hat."""
    offen = Auftrag.objects.filter(abgeholt_am__isnull=True,
                                   angelegt_am__gte=timezone.now() - AUFTRAG_GILT)  # fmt: skip
    return {a.geraet_id: a for a in offen.order_by("angelegt_am")}


def letzte_auftraege():
    return Auftrag.objects.filter(
        angelegt_am__gte=timezone.now() - AUFTRAEGE_ZEIGEN
    ).select_related("geraet")[:20]


def fristen() -> None:
    """Schaltaufträge sind nach 90 Tagen nur noch im Änderungsprotokoll."""
    Auftrag.objects.filter(angelegt_am__lt=timezone.now() - dt.timedelta(days=90)).delete()
