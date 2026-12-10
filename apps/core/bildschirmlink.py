"""Eine Seite auf einem anderen Bildschirm zeigen (ADR 0271): ein Link mit Code, der ohne
Anmeldung nur diese Seite zeigt und der steuernden Person folgt – für Fernseher, Beamer-PC oder
Tablet, die nicht am eigenen Gerät hängen. Kein Kundenmonitor wird dafür umgeschaltet (das ist
ADR 0269). Der Link gilt nur für die gewählte Dauer; jeder Start erzeugt einen neuen."""

import datetime as dt
import json
import secrets
from urllib.parse import urlencode

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.core.models import BildschirmLink

DAUERN = [(30, "30 Minuten"), (60, "1 Stunde"), (120, "2 Stunden"), (180, "3 Stunden"),
          (240, "4 Stunden")]  # fmt: skip
VORGABE_DAUER = 120
# Ohne Zeichen, die man beim Abtippen am Fernseher verwechselt (0/o, 1/l/i)
ZEICHEN = "abcdefghjkmnpqrstuvwxyz23456789"
LAENGE = 8
AUFHEBEN = dt.timedelta(days=1)  # abgelaufene Links danach löschen


def darf(benutzer, inhalt) -> bool:
    """Einen Link erzeugen, steuern und beenden darf, wer den Inhalt selbst zeigen darf."""
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, inhalt.recht)


def daten_lesen(inhalt, quelle) -> dict:
    """Nur die Angaben, die der Inhalt erlaubt, als Text (aus einer Adresse oder einem Formular)."""
    return {p: str(quelle.get(p, ""))[:40] for p in inhalt.parameter if quelle.get(p)}


def laufend():
    return BildschirmLink.objects.filter(bis__gt=timezone.now())


def zum_inhalt(inhalt, daten: dict) -> list[BildschirmLink]:
    """Laufende Links, die genau diesen Inhalt mit diesen Angaben zeigen."""
    return [b for b in laufend().filter(inhalt=inhalt.kennung).order_by("pk") if b.daten == daten]


def zum_code(code: str) -> BildschirmLink | None:
    """Der laufende Link zu einem Code – ``None`` bei unbekanntem oder abgelaufenem Code."""
    return laufend().filter(code=(code or "").strip().lower()).first()


def _neuer_code() -> str:
    while True:
        code = "".join(secrets.choice(ZEICHEN) for _ in range(LAENGE))
        if not BildschirmLink.objects.filter(code=code).exists():
            return code


def starten(inhalt, daten: dict, minuten: int, von) -> BildschirmLink:
    """Neuen Link für ``minuten`` erzeugen. Ein laufender Link zum selben Inhalt endet dabei –
    ein alter Link ist damit wertlos. Beginnt bei der ersten Folie."""
    jetzt = timezone.now()
    BildschirmLink.objects.filter(bis__lt=jetzt - AUFHEBEN).delete()
    for alt in zum_inhalt(inhalt, daten):
        beenden(alt)
    minuten = max(1, min(int(minuten), max(m for m, _ in DAUERN)))
    return BildschirmLink.objects.create(
        code=_neuer_code(), inhalt=inhalt.kennung, titel=inhalt.titel, daten=daten, von=von,
        beginn=jetzt, bis=jetzt + dt.timedelta(minutes=minuten),
    )  # fmt: skip


def beenden(b: BildschirmLink) -> None:
    """Sofort beenden: der Bildschirm zeigt beim nächsten Nachfragen nichts mehr."""
    b.bis = timezone.now()
    b.save(update_fields=["bis", "geaendert_am"])


def folgen(inhalt, daten: dict, folie: int, schritt: int) -> int:
    """Folie und Schritt der steuernden Seite an alle Links mit diesem Inhalt; Anzahl."""
    pks = [b.pk for b in zum_inhalt(inhalt, daten)]
    return BildschirmLink.objects.filter(pk__in=pks).update(
        folie=max(0, min(int(folie), 999)), schritt=max(0, min(int(schritt), 999)),
        geaendert_am=timezone.now(),
    )  # fmt: skip


def rest(b: BildschirmLink) -> str:
    """Restzeit zum Anzeigen, z. B. „1:47 h“ oder „12 min“."""
    minuten = max(0, int((b.bis - timezone.now()).total_seconds() // 60))
    return f"{minuten // 60}:{minuten % 60:02d} h" if minuten >= 60 else f"{minuten} min"


def adresse(request, b: BildschirmLink) -> str:
    """Der vollständige Link zum Öffnen auf dem anderen Bildschirm."""
    return request.build_absolute_uri(reverse("core:bildschirm", args=[b.code]))


def steuer_html(request, inhalt, daten: dict) -> str:
    """Für die steuernde Seite: laufender Link mit Restzeit, „Link zeigen“ und „Beenden“ samt
    der Adresse für die Schritte, sonst der Knopf „Auf anderem Bildschirm zeigen“."""
    if not darf(request.user, inhalt):
        return ""
    laufende = zum_inhalt(inhalt, daten)
    neu = reverse("core:bildschirm_neu") + "?" + urlencode({"inhalt": inhalt.kennung, **daten})
    return render_to_string("core/_bildschirm_link.html", {
        "laufende": [(b, rest(b)) for b in laufende], "neu": neu, "inhalt": inhalt,
        "folgen": reverse("core:bildschirm_folgen") if laufende else "",
        "daten_json": json.dumps(daten),
    }, request=request)  # fmt: skip
