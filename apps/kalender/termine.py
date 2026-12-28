"""Was jemand im Kalender sieht und eintragen darf, und die Termine eines Zeitraums (ADR 0250,
0253: „Mein Kalender“ mit privaten Terminen, eigenen Einsätzen und Freigaben).

Zu den Kalendern kommen Termine aus bintafeln selbst: die Schließzeiten der Ausgabestellen und,
was Module über ``Modul.kalender`` anbieten (z. B. die Termine der Warteliste).
"""

import datetime as dt
import re
from dataclasses import dataclass

from dateutil.rrule import rrulestr
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.kalender.abgleich import ortszeit
from apps.kalender.models import Kalender, Termin
from apps.konten import rollen

SCHLIESSZEITEN = "schliesszeiten"
HOECHSTENS = 1000  # Vorkommen einer Serie in einem Zeitraum


MEIN = "kalender.mein"
ALLE_RECHTE = ("kalender.sehen", "kalender.verwalten", MEIN)


def verwaltet(benutzer) -> bool:
    return rollen.hat_recht(benutzer, "kalender.verwalten")


def hat_kalender(benutzer) -> bool:
    """Darf die Person überhaupt einen Kalender sehen (gemeinsame oder „Mein Kalender“)?"""
    return rollen.hat_recht(benutzer, *ALLE_RECHTE)


def ist_mitglied(benutzer) -> bool:
    """Aktives Mitglied des Vereins, dessen Mitgliedschaft mit diesem Konto verbunden ist."""
    from django.core.exceptions import ObjectDoesNotExist

    try:
        mitglied = benutzer.mitglied
    except (ObjectDoesNotExist, AttributeError):
        return False
    return mitglied.ist_mitglied(timezone.localdate())


def freigegeben(benutzer, kalender: Kalender) -> bool:
    """Ist ein gemeinsamer Kalender für die Person freigegeben (ADR 0253)? Über ihre Rollen, sie
    selbst, „alle Mitarbeitenden“ oder „alle Mitglieder“. Ein Kalender ohne jede Freigabe gilt wie
    bisher für alle mit „Kalender sehen“. Ohne „verwaltet sieht alles“ – das prüft
    ``sichtbare()``."""
    if kalender.besitzer_id or not hat_kalender(benutzer):
        return False
    rollen_ids = {k.pk for k in kalender.sehen.all()}
    personen_ids = {k.pk for k in kalender.personen.all()}
    if rollen_ids & set(benutzer.groups.values_list("pk", flat=True)):
        return True
    if benutzer.pk in personen_ids or kalender.fuer_alle:
        return True
    if kalender.fuer_mitglieder and ist_mitglied(benutzer):
        return True
    ohne_freigabe = not (rollen_ids or personen_ids or kalender.fuer_mitglieder)
    return ohne_freigabe and rollen.hat_recht(benutzer, "kalender.sehen")


def sichtbare(benutzer, verwaltete=True):
    """Kalender, die die Person sieht: die für sie freigegebenen und ihr privater. Wer Kalender
    einrichtet, sieht alle gemeinsamen (``verwaltete=False``: nur die freigegebenen, z. B. für
    Erinnerungen) – private Kalender anderer nie."""
    if not hat_kalender(benutzer):
        return Kalender.objects.none()
    gezeigt = Kalender.objects.filter(zeigen=True, besitzer__isnull=True)  # Zugang: nur gewählte
    if verwaltete and verwaltet(benutzer):
        ids = list(gezeigt.values_list("pk", flat=True))
    else:
        ids = [k.pk for k in gezeigt.prefetch_related("sehen", "personen")
               if freigegeben(benutzer, k)]  # fmt: skip
    return Kalender.objects.filter(Q(pk__in=ids) | Q(besitzer=benutzer))


def privater(benutzer, anlegen=False) -> Kalender | None:
    """Der private Kalender der Person; mit ``anlegen`` beim ersten Mal angelegt."""
    k = Kalender.objects.filter(besitzer=benutzer).first()
    if k is None and anlegen and rollen.hat_recht(benutzer, MEIN):
        k = Kalender.objects.create(name="Privat", besitzer=benutzer, farbe="6")
    return k


def darf_eintragen(benutzer, kalender: Kalender) -> bool:
    if kalender.besitzer_id:
        return kalender.besitzer_id == benutzer.pk
    if kalender.nur_lesen:
        return False
    if verwaltet(benutzer):
        return True
    return (sichtbare(benutzer).filter(pk=kalender.pk).exists()
            and kalender.eintragen.filter(pk__in=benutzer.groups.all()).exists())  # fmt: skip


def eintragbare(benutzer) -> list[Kalender]:
    privater(benutzer, anlegen=True)
    return [k for k in sichtbare(benutzer) if darf_eintragen(benutzer, k)]


# Wiederholungen, die sich in bintafeln einstellen lassen; andere nur im Kalenderprogramm
WIEDERHOLUNGEN = [("", "keine"), ("DAILY", "täglich"), ("WEEKLY", "wöchentlich"),
                  ("MONTHLY", "monatlich"), ("YEARLY", "jährlich")]  # fmt: skip


def einfache_wiederholung(regel: str) -> tuple[str, dt.date | None] | None:
    """(Art, bis) einer einfachen Regel, sonst None (z. B. „jeden 2. Dienstag“)."""
    if not regel:
        return "", None
    teile = dict(t.split("=", 1) for t in regel.split(";") if "=" in t)
    art = teile.pop("FREQ", "")
    bis = teile.pop("UNTIL", None)
    if teile or art not in dict(WIEDERHOLUNGEN):
        return None
    if bis:
        try:
            bis = dt.datetime.strptime(bis[:8], "%Y%m%d").date()
        except ValueError:
            return None
    return art, bis


def regel(art: str, bis: dt.date | None, ganztags: bool) -> str:
    if not art:
        return ""
    if not bis:
        return f"FREQ={art}"
    if ganztags:
        return f"FREQ={art};UNTIL={bis:%Y%m%d}"
    ende = timezone.make_aware(dt.datetime.combine(bis, dt.time(23, 59, 59)))
    return f"FREQ={art};UNTIL={ende.astimezone(dt.UTC):%Y%m%dT%H%M%SZ}"


@dataclass
class Eintrag:
    titel: str
    beginn: dt.datetime
    ende: dt.datetime
    ganztags: bool
    quelle: str  # Name des Kalenders oder der Quelle
    farbe: str  # 0…7, "grau" oder die selbst gewählte Farbe "#rrggbb" (ADR 0256)
    ort: str = ""
    beschreibung: str = ""
    link: str = ""
    uid: str = ""
    serie: bool = False
    # Adresse zum Verschieben auf einen anderen Tag (Ziehen im Kalender); leer = nicht verschiebbar
    verschieben: str = ""
    # Kennung der Quelle wie in ``quellen()``, für die selbst gewählte Farbe
    kennung: str = ""

    @property
    def tage(self) -> list[dt.date]:
        """Die Tage, an denen der Termin im Kalender steht."""
        erster = timezone.localtime(self.beginn).date()
        letzter = timezone.localtime(self.ende).date()
        if self.ganztags or (self.ende > self.beginn
                             and timezone.localtime(self.ende).time() == dt.time()):  # fmt: skip
            letzter -= dt.timedelta(days=1)
        return [erster + dt.timedelta(days=i) for i in range(max((letzter - erster).days, 0) + 1)]


def _vorkommen(termin: Termin, von: dt.datetime, bis: dt.datetime, ersetzt: set[str]):
    """Beginn jedes Vorkommens im Zeitraum (örtliche Zeit, mit Zeitzone)."""
    dauer = termin.ende - termin.beginn
    if not termin.wiederholung:
        if termin.beginn < bis and termin.ende + (dt.timedelta(seconds=1) if not dauer
                                                   else dt.timedelta()) > von:  # fmt: skip
            yield termin.beginn
        return
    start = timezone.localtime(termin.beginn).replace(tzinfo=None)
    try:
        r = rrulestr(f"RRULE:{termin.wiederholung}", dtstart=start, ignoretz=True)
    except (ValueError, TypeError):
        yield termin.beginn
        return
    unten = timezone.localtime(von).replace(tzinfo=None) - dauer
    oben = timezone.localtime(bis).replace(tzinfo=None)
    aus = set(termin.ausnahmen) | ersetzt
    for n, zeitpunkt in enumerate(r.xafter(unten, inc=True)):
        if zeitpunkt >= oben or n >= HOECHSTENS:
            break
        beginn = timezone.make_aware(zeitpunkt)
        if ortszeit(beginn) not in aus:
            yield beginn


def _link(t: Termin, beginn: dt.datetime) -> str:
    """Zum Termin; bei einer Serie mit dem Tag, damit sich auch nur dieser eine löschen lässt."""
    link = reverse("kalender:termin", args=[t.pk])
    return f"{link}?am={ortszeit(beginn)}" if t.wiederholung else link


def _aus_kalendern(benutzer, von, bis, aus: set[str]) -> list[Eintrag]:
    kalender = [k for k in sichtbare(benutzer) if f"k{k.pk}" not in aus]
    termine = (
        Termin.objects.filter(kalender__in=kalender, quelle="")  # ohne Abbilder der Module
        .filter(
            Q(wiederholung="", beginn__lt=bis, ende__gte=von)
            | (~Q(wiederholung="") & Q(beginn__lt=bis))
        )
        .select_related("kalender")
    )
    ersetzt = {}
    for t in termine:
        if t.abweichung_von:
            ersetzt.setdefault((t.kalender_id, t.uid), set()).add(ortszeit(t.abweichung_von))
    # verschieben lassen sich nur einzelne Termine (keine Serie) in Kalendern, in die man einträgt
    beschreibbar = {k.pk for k in kalender if darf_eintragen(benutzer, k)}
    ergebnis = []
    for t in termine:
        dauer = t.ende - t.beginn
        verschiebbar = (t.kalender_id in beschreibbar and not t.wiederholung
                        and not t.abweichung_von)  # fmt: skip
        frei = ersetzt.get((t.kalender_id, t.uid), set()) if not t.abweichung_von else set()
        for beginn in _vorkommen(t, von, bis, frei):
            ergebnis.append(Eintrag(
                titel=t.titel, beginn=beginn, ende=beginn + dauer, ganztags=t.ganztags,
                quelle=t.kalender.name, farbe=t.kalender.farbe, kennung=f"k{t.kalender_id}",
                ort=t.ort,
                beschreibung=t.beschreibung, link=_link(t, beginn),
                uid=f"{t.uid}-{beginn:%Y%m%dT%H%M}" if t.wiederholung else t.uid,
                serie=bool(t.wiederholung or t.abweichung_von),
                verschieben=reverse("kalender:termin_verschieben", args=[t.pk])
                if verschiebbar else "",
            ))  # fmt: skip
    return ergebnis


def _tag(tag: dt.date) -> dt.datetime:
    return timezone.make_aware(dt.datetime.combine(tag, dt.time()))


def _schliesszeiten(von, bis) -> list[Eintrag]:
    from apps.ausgabe.models import Schliesszeit

    zeiten = Schliesszeit.objects.filter(
        von__lte=timezone.localtime(bis).date(), bis__gte=timezone.localtime(von).date(),
        ausgabestelle__aktiv=True).select_related("ausgabestelle")  # fmt: skip
    return [Eintrag(
        titel=f"{z.ausgabestelle} geschlossen" + (f" ({z.bezeichnung})" if z.bezeichnung else ""),
        beginn=_tag(z.von), ende=_tag(z.bis + dt.timedelta(days=1)), ganztags=True,
        quelle="Schließzeiten", farbe="grau", kennung=SCHLIESSZEITEN,
        uid=f"schliesszeit-{z.pk}@bintafeln",
    ) for z in zeiten]  # fmt: skip


def _gemeinsam(benutzer) -> bool:
    """Schließzeiten und Termine der Module sieht nur, wer gemeinsame Kalender sieht – nicht wer
    nur „Mein Kalender“ hat."""
    return rollen.hat_recht(benutzer, "kalender.sehen", "kalender.verwalten")


def modul_quellen() -> list[tuple[str, str]]:
    """(Kennung, Titel) der eingeschalteten Module, die Termine für den Kalender anbieten."""
    from apps.core import module

    return [(f"m:{m.kennung}", m.titel) for m in module.alle()
            if m.kalender and module.aktiv(m.kennung)]  # fmt: skip


def modul_ziele() -> dict[str, Kalender]:
    """Kalender je Modul-Quelle, deren Termine die Tafel in einen gemeinsamen Kalender gelegt
    hat (``Kalender.mit_quellen``). Solche Termine stehen nur dort – wer den Kalender nicht
    sieht, sieht sie im Kalender nicht."""
    ziele = {}
    for k in Kalender.objects.filter(besitzer__isnull=True).exclude(mit_quellen=[]).order_by("pk"):
        for kennung in k.mit_quellen or []:
            ziele.setdefault(kennung, k)
    return ziele


def modul_zuordnen(kalender: Kalender, kennungen) -> None:
    """Legt die Modul-Quellen ``kennungen`` in ``kalender`` – und nimmt sie aus jedem anderen."""
    erlaubt = {k for k, _ in modul_quellen()}
    neu = [k for k in kennungen if k in erlaubt]
    for anderer in Kalender.objects.exclude(pk=kalender.pk).exclude(mit_quellen=[]):
        rest = [k for k in anderer.mit_quellen if k not in neu]
        if rest != anderer.mit_quellen:
            anderer.mit_quellen = rest
            anderer.save(update_fields=["mit_quellen"])
    if neu != kalender.mit_quellen:
        kalender.mit_quellen = neu
        kalender.save(update_fields=["mit_quellen"])


def _aus_modulen(benutzer, von, bis, aus, ziele) -> list[Eintrag]:
    """Termine der Module, die in einem gemeinsamen Kalender stehen: mit dessen Namen und Farbe,
    ein- und ausgeblendet mit ihm."""
    from apps.core import module

    sichtbar = {k.pk for k in sichtbare(benutzer)} if ziele else set()
    liste = []
    for m in module.alle():
        ziel = ziele.get(f"m:{m.kennung}")
        if ziel is None or not m.kalender or not module.aktiv(m.kennung):
            continue
        if ziel.pk not in sichtbar or f"k{ziel.pk}" in aus:
            continue
        for e in m.kalender(benutzer, von, bis) or []:
            liste.append(Eintrag(quelle=ziel.name, farbe=ziel.farbe, kennung=f"k{ziel.pk}", **e))
    return liste


def quellen(benutzer) -> list[tuple[str, str, str]]:
    """(Kennung, Name, Farbe) aller Kalender und Quellen, die die Person ein- und ausblenden
    kann."""
    from apps.core import module

    eigene = eigene_farben(benutzer)
    liste = [(f"k{k.pk}", k.name, k.farbe) for k in sichtbare(benutzer)]
    ziele = einsaetze_ziele(benutzer)
    for kennung, titel in einsatz_quellen(benutzer):
        if kennung not in ziele:  # sonst stehen die Einsätze im gewählten Kalender (ADR 0258)
            liste.append((kennung, f"Meine Einsätze: {titel}", "grau"))
    if not _gemeinsam(benutzer):
        return _gefaerbt(liste, eigene)
    liste.append((SCHLIESSZEITEN, "Schließzeiten der Ausgabestellen", "grau"))
    in_kalender = modul_ziele()
    for m in module.alle():
        if (
            f"m:{m.kennung}" in in_kalender
        ):  # steht in einem gemeinsamen Kalender, keine eigene Zeile
            continue
        if m.kalender and module.aktiv(m.kennung) and m.kalender(benutzer, None, None) is not None:
            liste.append((f"m:{m.kennung}", f"{m.titel}", "grau"))
    return _gefaerbt(liste, eigene)


def _gefaerbt(liste, eigene):
    return [(k, name, eigene.get(k, farbe)) for k, name, farbe in liste]


def eintraege(benutzer, von: dt.date, bis: dt.date, aus=frozenset()) -> list[Eintrag]:
    """Alle Termine vom Tag ``von`` bis vor dem Tag ``bis``, nach Beginn sortiert. ``aus``:
    ausgeblendete Kennungen aus ``quellen()``."""
    from apps.core import module

    anfang, schluss = _tag(von), _tag(bis)
    liste = _aus_kalendern(benutzer, anfang, schluss, set(aus))
    ziele = einsaetze_ziele(benutzer)
    kalender_ = {f"k{k.pk}": k for k in sichtbare(benutzer)} if ziele else {}
    for m in module.alle():
        if not m.meine_termine or not module.aktiv(m.kennung):
            continue
        kennung = f"e:{m.kennung}"
        ziel = kalender_.get(ziele.get(kennung, ""))
        if ziel is not None:  # im gewählten Kalender, mit dessen Namen und Farbe (ADR 0258)
            if ziele[kennung] in aus:
                continue
            art = {"quelle": ziel.name, "farbe": ziel.farbe, "kennung": ziele[kennung]}
        elif kennung in aus:
            continue
        else:
            art = {"quelle": f"Meine Einsätze: {m.titel}", "farbe": "grau", "kennung": kennung}
        for e in m.meine_termine(benutzer, von, bis) or []:
            liste.append(Eintrag(**art, **e))
    in_kalender = modul_ziele()
    liste += _aus_modulen(benutzer, von, bis, set(aus), in_kalender)
    if not _gemeinsam(benutzer):
        return _sortiert(benutzer, liste)
    if SCHLIESSZEITEN not in aus:
        liste += _schliesszeiten(anfang, schluss)
    for m in module.alle():
        if not m.kalender or f"m:{m.kennung}" in aus or not module.aktiv(m.kennung):
            continue
        if f"m:{m.kennung}" in in_kalender:
            continue
        for e in m.kalender(benutzer, von, bis) or []:
            liste.append(Eintrag(quelle=m.titel, farbe="grau", kennung=f"m:{m.kennung}", **e))
    return _sortiert(benutzer, liste)


def _sortiert(benutzer, liste: list[Eintrag]) -> list[Eintrag]:
    eigene = eigene_farben(benutzer)
    for e in liste:
        e.farbe = eigene.get(e.kennung, e.farbe)
    return sorted(liste, key=lambda e: (not e.ganztags, e.beginn, e.titel))


# Selbst gewählte Farben der Quellen (ADR 0256): je Person am Konto in
# ``Benutzer.listen_spalten_aus`` unter ``kalender:farben`` (Kennung → "#rrggbb");
# „Werkseinstellungen“ vergisst sie wie die anderen Ansichten.
# Ohne eigene Wahl gilt die Farbe des Kalenders bzw. grau.
FARBEN_SCHLUESSEL = "kalender:farben"
# Werte der festen Farben wie in bintafeln.css (.kal-farbe-…), als Startwert im Farbfeld
FARBWERTE = {"0": "#2a78d6", "1": "#eb6834", "2": "#1baf7a", "3": "#eda100", "4": "#e87ba4",
             "5": "#008300", "6": "#6250d6", "7": "#e34948", "grau": "#8a918c"}  # fmt: skip
_HEX = re.compile(r"^#[0-9a-f]{6}$")


def ist_eigene_farbe(farbe: str) -> bool:
    return bool(_HEX.match(farbe or ""))


def farbwert(farbe: str) -> str:
    """Die Farbe als "#rrggbb" (für das Farbfeld)."""
    return farbe if ist_eigene_farbe(farbe) else FARBWERTE.get(farbe, FARBWERTE["grau"])


def eigene_farben(benutzer) -> dict[str, str]:
    daten = getattr(benutzer, "listen_spalten_aus", None) or {}
    gemerkt = daten.get(FARBEN_SCHLUESSEL) or {}
    return {k: v for k, v in gemerkt.items() if isinstance(v, str) and ist_eigene_farbe(v)}


def farbe_setzen(benutzer, kennung: str, farbe: str | None) -> bool:
    """Merkt die Farbe ``farbe`` ("#rrggbb") für die Quelle ``kennung``; leer oder ``None``
    nimmt die eigene Wahl zurück. Nur Quellen, die die Person sieht; False sonst."""
    farbe = (farbe or "").strip().lower()
    if kennung not in {q[0] for q in quellen(benutzer)}:
        return False
    if farbe and not ist_eigene_farbe(farbe):
        return False
    daten = dict(benutzer.listen_spalten_aus or {})
    farben = eigene_farben(benutzer)
    if farbe:
        farben[kennung] = farbe
    else:
        farben.pop(kennung, None)
    if farben:
        daten[FARBEN_SCHLUESSEL] = farben
    else:
        daten.pop(FARBEN_SCHLUESSEL, None)
    benutzer.listen_spalten_aus = daten
    benutzer.save(update_fields=["listen_spalten_aus"])
    return True


# „Meine Einsätze“ in einem vorhandenen Kalender zeigen (ADR 0258): je Person am Konto unter
# ``kalender:einsaetze_in`` (Kennung der Einsätze, z. B. "e:fahrdienst" → Kennung des Kalenders
# "k<pk>"). Die Einsätze bleiben in bintafeln; sie stehen nur mit Name und Farbe des Kalenders
# darin und werden mit ihm ein- und ausgeblendet. Ohne Wahl: eigene Zeile wie bisher.
EINSAETZE_SCHLUESSEL = "kalender:einsaetze_in"


def einsatz_quellen(benutzer) -> list[tuple[str, str]]:
    """(Kennung, Titel des Moduls) der Einsätze, die die Person hat."""
    from apps.core import module

    return [(f"e:{m.kennung}", m.titel) for m in module.alle()
            if m.meine_termine and module.aktiv(m.kennung)
            and m.meine_termine(benutzer, None, None) is not None]  # fmt: skip


def _kalender_kennungen(benutzer) -> set[str]:
    return {f"k{pk}" for pk in sichtbare(benutzer).values_list("pk", flat=True)}


def einsaetze_ziele(benutzer) -> dict[str, str]:
    """Gewählter Kalender je Einsatz-Quelle – nur Kalender, die die Person noch sieht."""
    daten = getattr(benutzer, "listen_spalten_aus", None) or {}
    gemerkt = daten.get(EINSAETZE_SCHLUESSEL) or {}
    if not gemerkt:
        return {}
    sichtbar = _kalender_kennungen(benutzer)
    return {k: v for k, v in gemerkt.items() if isinstance(v, str) and v in sichtbar}


def einsaetze_zuordnen(benutzer, quelle: str, ziel: str) -> bool:
    """Legt die Einsätze ``quelle`` in den Kalender ``ziel`` ("k<pk>"); leer = eigene Zeile.
    False, wenn die Person die Einsätze oder den Kalender nicht hat."""
    if quelle not in dict(einsatz_quellen(benutzer)):
        return False
    if ziel and ziel not in _kalender_kennungen(benutzer):
        return False
    daten = dict(benutzer.listen_spalten_aus or {})
    ziele = dict(daten.get(EINSAETZE_SCHLUESSEL) or {})
    if ziel:
        ziele[quelle] = ziel
    else:
        ziele.pop(quelle, None)
    if ziele:
        daten[EINSAETZE_SCHLUESSEL] = ziele
    else:
        daten.pop(EINSAETZE_SCHLUESSEL, None)
    benutzer.listen_spalten_aus = daten
    benutzer.save(update_fields=["listen_spalten_aus"])
    return True
