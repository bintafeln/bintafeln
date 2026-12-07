"""Anmeldeprotokoll (ADR 0117): erfolgreiche Anmeldungen, Fehlversuche und Abmeldungen mit IP und
Browser/System für die IT-Sicherheit. Erfolg und falscher Zwei-Faktor-Code tragen die Ansichten
selbst ein; falsche Passwörter fängt das Signal ``user_login_failed`` ab, Abmeldungen (auch die
automatischen) das Signal ``user_logged_out``. Aufbewahrung je Tafel einstellbar, danach
automatisch gelöscht (``fristen_anwenden``)."""

from datetime import timedelta

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver
from django.utils import timezone

from apps.core import besucher

# Abmeldungen stehen als eigener Hinweis im Protokoll (``grund`` beginnt mit „Abmeldung“).
ABMELDUNG = "Abmeldung"
ABMELDUNG_AUTOMATISCH = "Abmeldung (automatisch)"
ABMELDUNG_ABGELAUFEN = "Abmeldung (Sitzung abgelaufen)"
# Woher die Anmeldung kam – in der Sitzung gemerkt, damit eine Abmeldung, die der Server ohne
# Anfrage vornimmt (``apps.konten.sitzungen``), dasselbe Gerät nennt
SITZUNG_IP = "anmeldung_ip"
SITZUNG_BROWSER = "anmeldung_browser"


def _ip(request) -> str | None:
    """Echte Besucher-IP hinter dem Proxy (siehe ``apps.core.besucher``)."""
    if request is None:
        return None
    return besucher.ip(request) or None


def _browser(request) -> str:
    if request is None:
        return ""
    return (request.META.get("HTTP_USER_AGENT", "") or "")[:300]


def eintragen(request, benutzername, erfolg, *, benutzer=None, grund="", ip=None, browser="",
              zeitpunkt=None) -> None:  # fmt: skip
    """Eine Anmeldung oder einen Fehlversuch festhalten – außer das Protokoll ist aus. Ohne Anfrage
    (Abmeldung durch den Server) kommen IP, Browser und Zeitpunkt als eigene Angaben."""
    from apps.konten.models import AnmeldeEinstellungen, AnmeldeProtokoll

    if AnmeldeEinstellungen.laden().protokoll_tage == 0:
        return
    AnmeldeProtokoll.objects.create(
        benutzer=benutzer, benutzername=(benutzername or "")[:150], erfolg=erfolg, grund=grund,
        ip=_ip(request) if request is not None else ip, browser=_browser(request) or browser[:300],
        zeitpunkt=zeitpunkt or timezone.now(),
    )  # fmt: skip


def fristen_anwenden(jetzt=None) -> int:
    """Einträge löschen, die älter als die eingestellte Frist sind; bei „aus“ alle (ADR 0117)."""
    from apps.konten.models import AnmeldeEinstellungen, AnmeldeProtokoll

    tage = AnmeldeEinstellungen.laden().protokoll_tage
    if tage == 0:
        anzahl, _ = AnmeldeProtokoll.objects.all().delete()
        return anzahl
    grenze = (jetzt or timezone.now()) - timedelta(days=tage)
    anzahl, _ = AnmeldeProtokoll.objects.filter(zeitpunkt__lt=grenze).delete()
    return anzahl


@receiver(user_login_failed)
def _fehlversuch(sender, credentials=None, request=None, **kwargs):
    """Falsches Passwort oder unbekannter Benutzername: ``authenticate`` meldet den Fehlversuch."""
    name = (credentials or {}).get("username", "")
    eintragen(request, name, False, grund="Passwort")


@receiver(user_logged_in)
def _anmeldung_merken(sender, request=None, user=None, **kwargs):
    """IP und Browser der Anmeldung in der Sitzung merken (für ``apps.konten.sitzungen``)."""
    if request is None or not hasattr(request, "session"):
        return
    request.session[SITZUNG_IP] = _ip(request)
    request.session[SITZUNG_BROWSER] = _browser(request)


@receiver(user_logged_out)
def _abmeldung(sender, request=None, user=None, **kwargs):
    """Jede Abmeldung: der Knopf „Abmelden“ ebenso wie die automatische (z. B. Ausgabestellen-Konto
    nach 30 Minuten ohne Eingabe); dort setzt die Middleware ``abmeldung_automatisch``."""
    if user is None or not getattr(user, "is_authenticated", False):
        return
    automatisch = getattr(request, "abmeldung_automatisch", False)
    eintragen(request, user.get_username(), True, benutzer=user,
              grund=ABMELDUNG_AUTOMATISCH if automatisch else ABMELDUNG)  # fmt: skip
