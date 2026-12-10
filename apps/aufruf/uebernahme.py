"""Den Kundenmonitor vorübergehend für eine andere Seite nutzen (ADR 0269).

Der Monitor einer Ausgabestelle behält seine Adresse. Er fragt ohnehin laufend nach dem Stand;
läuft eine Übernahme, wechselt er zu ``aufruf:uebernahme_anzeige`` (mit seinem Schlüssel) und zeigt
dort einen Monitorinhalt eines anderen Moduls (``apps.core.module.Monitorinhalt``). Die Person am
Laptop steuert auf ihrer Seite; jeder Schritt geht über ``folgen()`` an den Server, der Monitor holt
ihn sich ab. Nach ``bis`` oder mit ``beenden()`` zeigt der Monitor wieder den Aufruf. Solange eine
Übernahme läuft, lässt sich der Aufruf nicht starten (``ablauf.starten()``).
"""

import datetime as dt
import json
from urllib.parse import urlencode

from django.template.loader import render_to_string
from django.utils import timezone

from apps.aufruf.models import MonitorUebernahme

DAUERN = [(30, "30 Minuten"), (60, "1 Stunde"), (120, "2 Stunden"), (180, "3 Stunden"),
          (240, "4 Stunden")]  # fmt: skip
VORGABE_DAUER = 120


RECHT = "aufruf.monitor_uebernehmen"


def darf(benutzer, inhalt) -> bool:
    """Umschalten, steuern und zurückgeben: nur mit dem eigenen Recht (zunächst nur der Admin)
    und dem Recht des Inhalts."""
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, RECHT) and rollen.hat_recht(benutzer, inhalt.recht)


def ausgabe_laeuft(stelle) -> bool:
    """True, wenn der Aufruf an dieser Ausgabestelle heute gestartet und noch nicht zu Ende ist –
    dann sähen die wartenden Kunden statt ihrer Nummern die andere Seite."""
    from apps.aufruf import ablauf
    from apps.aufruf.models import AufrufEinstellungen

    heute = timezone.localdate()
    tag = ablauf.tag_holen(stelle, heute)
    if tag is None or tag.gestartet_am is None:
        return False
    if ablauf.beendet_durch_inaktivitaet(tag, AufrufEinstellungen.laden(stelle), heute):
        return False
    return tag.stand.get("index", 0) < len(tag.stand.get("gruppen", []))


def laufend():
    return MonitorUebernahme.objects.filter(bis__gt=timezone.now())


def von_stelle(stelle) -> MonitorUebernahme | None:
    """Die laufende Übernahme des Monitors dieser Ausgabestelle, sonst None."""
    return laufend().filter(ausgabestelle=stelle).first()


def daten_lesen(inhalt, quelle) -> dict:
    """Nur die Angaben, die der Inhalt erlaubt, als Text (aus einer Adresse oder einem Formular)."""
    return {p: str(quelle.get(p, ""))[:40] for p in inhalt.parameter if quelle.get(p)}


def starten(stelle, inhalt, daten: dict, minuten: int, von) -> MonitorUebernahme:
    """Den Monitor von ``stelle`` für ``minuten`` übernehmen; eine laufende Übernahme dort wird
    ersetzt. Beginnt bei der ersten Folie."""
    jetzt = timezone.now()
    minuten = max(1, min(int(minuten), max(m for m, _ in DAUERN)))
    u, _ = MonitorUebernahme.objects.update_or_create(ausgabestelle=stelle, defaults={
        "inhalt": inhalt.kennung, "titel": inhalt.titel, "daten": daten, "von": von,
        "beginn": jetzt, "bis": jetzt + dt.timedelta(minutes=minuten), "folie": 0, "schritt": 0,
    })  # fmt: skip
    return u


def beenden(u: MonitorUebernahme) -> None:
    """Monitor sofort zurückgeben: er zeigt beim nächsten Nachfragen wieder den Aufruf."""
    u.bis = timezone.now()
    u.save(update_fields=["bis", "geaendert_am"])


def zum_inhalt(inhalt, daten: dict):
    """Laufende Übernahmen, die genau diesen Inhalt mit diesen Angaben zeigen."""
    return [u for u in laufend().select_related("ausgabestelle").filter(inhalt=inhalt.kennung)
            if u.daten == daten]  # fmt: skip


def folgen(inhalt, daten: dict, folie: int, schritt: int) -> int:
    """Folie und Schritt der steuernden Seite an alle Monitore mit diesem Inhalt; Anzahl."""
    pks = [u.pk for u in zum_inhalt(inhalt, daten)]
    return MonitorUebernahme.objects.filter(pk__in=pks).update(
        folie=max(0, min(int(folie), 999)), schritt=max(0, min(int(schritt), 999)),
        geaendert_am=timezone.now(),
    )  # fmt: skip


def rest(u: MonitorUebernahme) -> str:
    """Restzeit zum Anzeigen, z. B. „1:47 h“ oder „12 min“."""
    minuten = max(0, int((u.bis - timezone.now()).total_seconds() // 60))
    return f"{minuten // 60}:{minuten % 60:02d} h" if minuten >= 60 else f"{minuten} min"


def steuer_html(request, inhalt, daten: dict) -> str:
    """Für die steuernde Seite (Hook ``Modul.auf_monitor``): laufende Übernahmen mit Restzeit und
    „Monitor zurückgeben“ samt der Adresse für die Schritte, sonst der Knopf „Auf Monitor“."""
    from django.urls import reverse

    from apps.aufruf.views import stellen_fuer

    if not darf(request.user, inhalt) or not stellen_fuer(request.user).exists():
        return ""
    laufende = zum_inhalt(inhalt, daten)
    neu = reverse("aufruf:uebernahme_neu") + "?" + urlencode({"inhalt": inhalt.kennung, **daten})
    return render_to_string("aufruf/_auf_monitor.html", {
        "laufende": [(u, rest(u)) for u in laufende], "neu": neu, "inhalt": inhalt,
        "folgen": reverse("aufruf:uebernahme_folgen") if laufende else "",
        "daten_json": json.dumps(daten),
    }, request=request)  # fmt: skip
