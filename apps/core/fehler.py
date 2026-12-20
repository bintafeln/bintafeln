"""Eigene Antwort bei fehlgeschlagener CSRF-Prüfung (ADR 0119).

Django bricht eine Anfrage mit ungültigem oder fehlendem CSRF-Token mit einer technischen
Sackgasse ab („Verboten (403) – CSRF-Verifizierung fehlgeschlagen“). Das passiert vor allem,
wenn eine Seite lange offen war (oder in einem zweiten Tab) und die Anmeldung inzwischen
abgelaufen ist: Das Formular trägt dann ein veraltetes Token. Bisher half nur, den Browser
ganz zu schließen.

Statt der Sackgasse schicken wir nicht angemeldete Besucher auf eine frische Anmeldeseite –
die bekommt ein neues Token, sodass die nächste Anmeldung sofort klappt. Angemeldete landen auf
der Startseite mit einem kurzen Hinweis (Nachtrag): Die alte Seite gilt nicht mehr, von der
Startseite aus geht es sofort weiter. Nur Anfragen, die eine Seite im Hintergrund schickt
(sofortiges Speichern, htmx), bekommen weiter den Status 403 – sie dürfen die Startseite nicht
für ein gelungenes Speichern halten.
"""

from django.contrib import messages
from django.shortcuts import redirect, render

HINWEIS = (
    "Die Seite war zu lange offen. Ihre letzte Eingabe wurde nicht gespeichert – "
    "bitte öffnen Sie die Seite neu und wiederholen Sie sie."
)


def _im_hintergrund(request) -> bool:
    """Schickt die Seite die Anfrage selbst (sofortiges Speichern, htmx, fetch)?

    Der Browser sagt es mit ``Sec-Fetch-Mode``: Nur ein Klick oder abgeschicktes Formular ist
    „navigate“. Ältere Browser ohne diese Angabe erkennen wir an den Köpfen von htmx und autosave.
    """
    kopf = request.headers
    if kopf.get("HX-Request") or kopf.get("X-Requested-With"):
        return True
    return kopf.get("Sec-Fetch-Mode", "navigate") != "navigate"


def csrf_fehler(request, reason=""):
    """Wird über ``settings.CSRF_FAILURE_VIEW`` aufgerufen, wenn die CSRF-Prüfung scheitert."""
    if not request.user.is_authenticated:
        messages.info(request, "Die Seite war zu lange offen. Bitte melden Sie sich erneut an.")
        return redirect("konten:anmelden")
    if _im_hintergrund(request):
        return render(request, "403.html", {"exception": HINWEIS}, status=403)
    messages.info(request, HINWEIS)
    return redirect("core:start")
