"""Automatische Arbeitszeiterfassung (ADR 0231).

Wer Arbeitszeit erfasst (``arbeitszeit.erfasst()``) und angemeldet eine Seite am Arbeitsort
aufruft, wird automatisch eingestempelt. Arbeitsort ist

- eine der bis zu drei Adressen (IP oder Netz) aus den Einstellungen der Arbeitszeit, oder
- ein Gerät, das die Person unter „Mein Konto“ als Arbeitsplatz gemerkt hat (signiertes Cookie,
  an das Konto gebunden; nur mit dem Recht ``arbeitszeit.geraet``).

„Gehen“ kommt von selbst (ADR 0239): Kommt am Arbeitsort die Ruhezeit lang (Vorgabe 15 Minuten)
keine Eingabe – keine Taste, keine Maus, kein Tippen auf dem Bildschirm, kein Seitenaufruf –,
endet die laufende Zeit zur Zeit der letzten Eingabe. Die Eingaben meldet ``static/js/
arbeitszeit_eingabe.js`` höchstens einmal je Minute an ``eingabe()``. Wer bei sich „Gehen von
Hand“ eingestellt hat, stempelt selbst. Die Adresse des Besuchers wird nie gespeichert;
die Buchung trägt nur das Kennzeichen „automatisch“.
"""

import datetime as dt
import ipaddress

from django.contrib import messages
from django.core import signing
from django.utils import timezone

from apps.core import besucher
from apps.konten import rollen
from apps.personal import arbeitszeit
from apps.personal.models import ArbeitszeitEinstellungen, Zeitbuchung

COOKIE = "bintafeln_arbeitsplatz"
COOKIE_TAGE = 400  # so lange, wie Browser ein Cookie höchstens behalten
SALZ = "bintafeln.arbeitsplatz"
RECHT_GERAET = "arbeitszeit.geraet"
# Sitzung: bis wann der nächste Blick nicht nötig ist (Zeitstempel) – höchstens einmal je Minute
SITZUNG_NAECHSTER = "arbeitszeit_auto_bis"
# Ob die Sitzung gerade am Arbeitsort ist – von der Middleware je Minute neu bestimmt, damit
# die Vorlage dafür keine Abfrage braucht
SITZUNG_AM_ORT = "arbeitszeit_am_ort"
ABSTAND_SEKUNDEN = 60


def netz(text: str):
    """Liest eine Adresse oder ein Netz („203.0.113.7“, „198.51.100.0/24“, „2001:db8::/48“)."""
    return ipaddress.ip_network(text.strip(), strict=False)


def _einstellungen(request) -> ArbeitszeitEinstellungen:
    # Je Seitenaufruf nur einmal laden (Middleware und Vorlage fragen beide)
    e = getattr(request, "_arbeitszeit_einstellungen", None)
    if e is None:
        e = request._arbeitszeit_einstellungen = ArbeitszeitEinstellungen.laden()
    return e


def am_ort_adresse(request, einstellungen=None) -> bool:
    """Ob der Seitenaufruf von einer der Adressen der Arbeitsorte kommt."""
    orte = (einstellungen or _einstellungen(request)).arbeitsorte
    if not orte:
        return False
    try:
        adresse = ipaddress.ip_address(besucher.ip(request))
    except ValueError:
        return False
    for ort in orte:
        try:
            if adresse in netz(ort):
                return True
        except ValueError:
            continue
    return False


# --- Arbeitsgerät (Cookie) ---------------------------------------------------------------


def _wert(benutzer) -> str:
    return signing.dumps({"b": benutzer.pk, "s": benutzer.arbeitsplatz_stand}, salt=SALZ)


def geraet_gemerkt(request) -> bool:
    """Ob dieses Gerät für das angemeldete Konto als Arbeitsplatz gemerkt ist: Cookie gültig,
    zum Konto passend, nicht durch „Alle vergessen“ überholt und das Recht noch vorhanden."""
    wert = request.COOKIES.get(COOKIE)
    benutzer = request.user
    if not wert or not benutzer.is_authenticated:
        return False
    try:
        inhalt = signing.loads(wert, salt=SALZ, max_age=dt.timedelta(days=COOKIE_TAGE))
    except signing.BadSignature:
        return False
    if inhalt.get("b") != benutzer.pk or inhalt.get("s") != benutzer.arbeitsplatz_stand:
        return False
    return rollen.hat_recht(benutzer, RECHT_GERAET)


def geraet_merken(request, antwort) -> None:
    antwort.set_cookie(
        COOKIE,
        _wert(request.user),
        max_age=COOKIE_TAGE * 24 * 3600,
        secure=request.is_secure(),
        httponly=True,
        samesite="Lax",
    )


def geraet_vergessen(antwort) -> None:
    antwort.delete_cookie(COOKIE, samesite="Lax")


def alle_geraete_vergessen(benutzer) -> None:
    """Jedes gemerkte Gerät dieses Kontos gilt ab sofort nicht mehr (z. B. Handy verloren)."""
    benutzer.arbeitsplatz_stand += 1
    benutzer.save(update_fields=["arbeitsplatz_stand"])


def konto_stand(request) -> dict | None:
    """Für „Mein Konto“: None, wenn die Person kein Gerät merken kann; sonst der Stand."""
    benutzer = request.user
    if not rollen.hat_recht(benutzer, RECHT_GERAET) or not arbeitszeit.darf_stempeln(benutzer):
        return None
    return {"gemerkt": geraet_gemerkt(request)}


# --- Kommen und Gehen ---------------------------------------------------------------------


def _ruhe(einstellungen) -> dt.timedelta:
    return dt.timedelta(minutes=einstellungen.ruhe_minuten)


def _beenden(buchung: Zeitbuchung) -> None:
    buchung.ende = max(buchung.zuletzt_aktiv or buchung.beginn,
                       buchung.beginn + dt.timedelta(minutes=1))  # fmt: skip
    buchung.ende_automatisch = True
    buchung.pause = False
    buchung.save(update_fields=["ende", "ende_automatisch", "pause"])


def ruhe_beenden(jetzt=None, benutzer=None) -> int:
    """Beendet offene Buchungen (außer bei Personen mit „Gehen von Hand“), deren letzte Eingabe
    am Arbeitsort länger als die Ruhezeit zurückliegt – mit dem Zeitpunkt dieser letzten
    Eingabe. Buchungen ohne einen Aufruf am Arbeitsort (z. B. von Hand von unterwegs
    gestempelt) bleiben offen. Läuft beim Seitenaufruf und alle fünf Minuten im Befehl
    ``benachrichtigungen_senden``. Liefert die Zahl der beendeten Buchungen."""
    jetzt = jetzt or timezone.now()
    e = ArbeitszeitEinstellungen.laden()
    buchungen = Zeitbuchung.objects.filter(
        ende__isnull=True,
        zuletzt_aktiv__lt=jetzt - _ruhe(e),
    ).exclude(benutzer__zeit_gehen="hand")
    if benutzer is not None:
        buchungen = buchungen.filter(benutzer=benutzer)
    anzahl = 0
    for b in buchungen:
        _beenden(b)
        anzahl += 1
    return anzahl


def _heute_selbst_gegangen(benutzer, jetzt) -> bool:
    """Heute schon von Hand „Gehen“ gestempelt: Dann an diesem Tag nicht wieder automatisch."""
    heute = timezone.localtime(jetzt).date()
    letzte = benutzer.zeitbuchungen.filter(ende__isnull=False).order_by("-ende", "-pk").first()
    if letzte is None or letzte.ende_automatisch or letzte.pause:
        return False
    return timezone.localtime(letzte.ende).date() == heute


def _ist_aufruf(request) -> bool:
    """Nur echte Seitenaufrufe zählen, kein Nachladen im Hintergrund (htmx, Abfragen per
    JavaScript): Sonst hielte ein offenes Fenster die Person ewig „bei der Arbeit“."""
    if request.headers.get("HX-Request"):
        return False
    modus = request.headers.get("Sec-Fetch-Mode")
    return modus is None or modus == "navigate"


def vorbeikommen(request, jetzt=None) -> str | None:
    """Ein Seitenaufruf einer angemeldeten Person: Ruhezeit prüfen, am Arbeitsort automatisch
    „Kommen“ stempeln bzw. die letzte Aktivität vermerken. Liefert „kommen“, „aktiv“ oder None."""
    benutzer = request.user
    jetzt = jetzt or timezone.now()
    if not arbeitszeit.darf_stempeln(benutzer):
        return None
    ruhe_beenden(jetzt, benutzer)
    e = _einstellungen(request)
    if not (am_ort_adresse(request, e) or geraet_gemerkt(request)):
        return None
    offen = arbeitszeit.laufend(benutzer, jetzt)
    if offen is not None:
        offen.zuletzt_aktiv = jetzt.replace(microsecond=0)
        offen.save(update_fields=["zuletzt_aktiv"])
        return "aktiv"
    if arbeitszeit.in_pause(benutzer, jetzt) or _heute_selbst_gegangen(benutzer, jetzt):
        return None
    b = arbeitszeit.kommen(benutzer, jetzt)
    b.automatisch = True
    b.zuletzt_aktiv = b.beginn
    b.save(update_fields=["automatisch", "zuletzt_aktiv"])
    messages.info(request, f"Arbeitszeit: „Kommen“ um {timezone.localtime(b.beginn):%H:%M} "
                           "automatisch gestempelt.")  # fmt: skip
    return "kommen"


def am_ort(request) -> bool:
    """Für die Vorlage: ob dieses Konto hier am Arbeitsort stempelt – dann meldet
    ``arbeitszeit_eingabe.js`` die Eingaben."""
    # Erst der Ort (ohne Arbeitsorte und Gerät meist ohne Abfrage), dann das Konto
    if not (geraet_gemerkt(request) or am_ort_adresse(request)):
        return False
    return arbeitszeit.darf_stempeln(request.user)


def am_ort_laut_sitzung(request) -> bool:
    """Für die Vorlage, ohne Abfrage: was die Middleware zuletzt über ``am_ort()`` vermerkt hat."""
    return bool(request.session.get(SITZUNG_AM_ORT))


def eingabe(request, jetzt=None) -> str | None:
    """Eine Eingabe auf einer offenen Seite (Taste, Maus, Tippen), gemeldet von
    ``arbeitszeit_eingabe.js``: zählt wie ein Seitenaufruf – die Zeit läuft weiter, oder nach
    einer Ruhezeit beginnt sie neu."""
    jetzt = jetzt or timezone.now()
    request.session[SITZUNG_NAECHSTER] = jetzt.timestamp() + ABSTAND_SEKUNDEN
    return vorbeikommen(request, jetzt)


class AutomatischMiddleware:
    """Ruft ``vorbeikommen()`` für angemeldete Personen auf – höchstens einmal je Minute und
    Sitzung, nur bei echten Seitenaufrufen. Steht nach der Zwei-Faktor-Prüfung."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        benutzer = getattr(request, "user", None)
        if benutzer is not None and benutzer.is_authenticated and _ist_aufruf(request):
            jetzt = timezone.now()
            if request.session.get(SITZUNG_NAECHSTER, 0) <= jetzt.timestamp():
                request.session[SITZUNG_NAECHSTER] = jetzt.timestamp() + ABSTAND_SEKUNDEN
                vorbeikommen(request, jetzt)
                request.session[SITZUNG_AM_ORT] = am_ort(request)
        return self.get_response(request)
