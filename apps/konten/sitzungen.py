"""Abgelaufene Anmeldungen auf dem Server beenden (ADR 0254).

Die Middleware meldet ein Ausgabestellen-Konto nach 30 Minuten ohne Eingabe erst ab, wenn das Gerät
die nächste Anfrage stellt (ADR 0059, 0249). Ein Tablet, das schläft oder dessen Browser im
Hintergrund liegt, fragt aber nichts mehr – die Anmeldung blieb dann auf dem Server bestehen und im
Anmeldeprotokoll stand keine Abmeldung. Ebenso endet die Sitzung eines Mitarbeitenden nach
``SESSION_COOKIE_AGE`` still. ``beenden()`` läuft deshalb alle fünf Minuten (Befehl
``benachrichtigungen_senden``): Es löscht solche Sitzungen und trägt die Abmeldung mit dem Zeitpunkt
ein, zu dem sie tatsächlich endete – mit IP und Browser der Anmeldung.
"""

import datetime as dt

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.utils import timezone

from apps.konten import anmeldeprotokoll
from apps.konten.middleware import StellenKontoMiddleware

BENUTZER = "_auth_user_id"


def _zeit(sekunden) -> dt.datetime:
    return dt.datetime.fromtimestamp(sekunden, tz=dt.UTC)


def beenden(jetzt=None) -> int:
    """Abgelaufene Sitzungen löschen und die Abmeldungen eintragen. Ergebnis: Zahl der beendeten
    Anmeldungen."""
    jetzt = jetzt or timezone.now()
    grenze = dt.timedelta(minutes=StellenKontoMiddleware.MINUTEN)
    Benutzer = get_user_model()
    beendet = 0
    for sitzung in Session.objects.all():
        daten = sitzung.get_decoded()  # nicht lesbar (z. B. anderer Schlüssel): {}
        pk = daten.get(BENUTZER)
        ende = grund = None
        if sitzung.expire_date <= jetzt:
            ende, grund = sitzung.expire_date, anmeldeprotokoll.ABMELDUNG_ABGELAUFEN
        elif pk and daten.get(StellenKontoMiddleware.SCHLUESSEL):
            zuletzt = _zeit(daten[StellenKontoMiddleware.SCHLUESSEL])
            if jetzt - zuletzt > grenze:
                konto = Benutzer.objects.filter(pk=pk, stelle__isnull=False).first()
                if konto:
                    ende, grund = zuletzt + grenze, anmeldeprotokoll.ABMELDUNG_AUTOMATISCH
        if ende is None:
            continue
        sitzung.delete()
        konto = Benutzer.objects.filter(pk=pk).first() if pk else None
        if konto is None:
            continue  # nicht angemeldet gewesen: nur aufräumen
        beendet += 1
        anmeldeprotokoll.eintragen(
            None, konto.get_username(), True, benutzer=konto, grund=grund, zeitpunkt=ende,
            ip=daten.get(anmeldeprotokoll.SITZUNG_IP),
            browser=daten.get(anmeldeprotokoll.SITZUNG_BROWSER) or "",
        )  # fmt: skip
    return beendet
