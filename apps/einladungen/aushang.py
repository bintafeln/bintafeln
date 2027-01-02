"""Einladungen auf den Aushang-Monitoren (ADR 0298, ADR 0080): je eingeschalteter Einladung eine
Folie mit den Namen, wer kommt und wer nicht. Zu- und absagen dort nur mit persönlicher PIN."""

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.einladungen import gaeste
from apps.einladungen.models import Einladung, Gast
from apps.konten import rollen

A = Gast.Antwort


def _sichtbare():
    return Einladung.objects.filter(
        am_monitor=True, ergebnis__isnull=True, datum__gte=timezone.localdate()
    ).order_by("datum", "pk")


def folien(wert, von, bis) -> list[tuple[str, str, str, str]]:
    """Der Zeitraum der Monitorseite gilt hier nicht: Gezeigt wird, was eingeschaltet ist, bis zum
    Tag der Veranstaltung."""
    ergebnis = []
    for e in _sichtbare():
        # Kunden nie mit Namen auf einem Monitor ohne Anmeldung
        alle = list(e.gaeste.filter(kundennummer=""))
        kunden = e.gaeste.exclude(kundennummer="")
        gruppen = []
        for antwort, titel, zeichen in ((A.JA, "Kommen", "✓"), (A.NEIN, "Kommen nicht", "✗"),
                                        (A.OFFEN, "Noch keine Antwort", "?")):  # fmt: skip
            wer = [g for g in alle if g.antwort == antwort]
            if wer:
                personen = len(wer) + sum(g.begleitung for g in wer if antwort == A.JA)
                gruppen.append({"titel": titel, "zeichen": zeichen, "zahl": len(wer),
                                "art": antwort or "offen", "gaeste": wer,
                                "personen": personen})  # fmt: skip
        html = render_to_string("einladungen/_aushang.html", {
            "e": e, "gruppen": gruppen, "weitere": kunden.count(),
            "weitere_ja": kunden.filter(antwort=A.JA).count(),
        })  # fmt: skip
        ergebnis.append((e.anlass, html, reverse("einladungen:einladung", args=[e.pk]), e.anlass))
    return ergebnis


def _gast(teil: str) -> Gast | None:
    if not teil.isdigit():
        return None
    return (Gast.objects.select_related("einladung", "adresse")
            .filter(pk=int(teil), kundennummer="", einladung__in=_sichtbare()).first())  # fmt: skip


def _konto(g: Gast):
    return g.adresse.konto_id if g.adresse else None


def platz(teil: str) -> dict | None:
    g = _gast(teil)
    if g is None:
        return None
    return {
        "titel": str(g.einladung), "wer": g.name, "wer_konto": _konto(g),
        "status": g.get_antwort_display(), "recht": gaeste.RECHT,
        "selbst": g.einladung.antwort_offen and _konto(g) is not None,
        "antwort": {"begleitung_max": g.einladung.begleitung_max, "begleitung": g.begleitung},
    }  # fmt: skip


def aendern(teil: str, daten, person, von: str, basis: str) -> str:
    g = _gast(teil)
    if g is None:
        raise ValueError("Diesen Gast gibt es auf dem Monitor nicht (mehr).")
    antwort = {"zusagen": A.JA, "absagen": A.NEIN}.get(daten.get("aktion"))
    if antwort is None:
        raise ValueError("Unbekannte Aktion.")
    if not rollen.hat_recht(person, gaeste.RECHT):
        if _konto(g) != person.pk:
            raise ValueError("Zu- und absagen kann hier nur die Person selbst (oder wer "
                             "Einladungen verwaltet).")  # fmt: skip
        if not g.einladung.antwort_offen:
            raise ValueError("Die Frist für die Antwort ist abgelaufen.")
    begleitung = str(daten.get("begleitung") or "0")
    # die Nachricht des Gastes bleibt stehen, der Monitor fragt nicht danach
    gaeste.setzen(g, antwort, int(begleitung) if begleitung.isdigit() else 0, g.nachricht, von,
                  g.einladung.begleitung_max)  # fmt: skip
    return f"{g.name} {g.get_antwort_display()}. Danke!"
