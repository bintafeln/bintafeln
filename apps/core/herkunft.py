"""Von wo jemand auf eine Seite kam, die in einem anderen Bereich des Menüs zu Hause ist.

Manche Seiten werden aus einem Ablauf heraus geöffnet, der woanders im Menü steht – der
Serienbrief aus der Jahreshauptversammlung oder dem Adressbuch. Wer so kommt, will dort bleiben:
Die öffnende Seite hängt ihre eigene Adresse als ``?von=…`` an. Das Menü zeigt dann weiter den
Bereich, aus dem man kam (``menue.menue()``), und die Seite bietet den Weg zurück an.
"""

from urllib.parse import urlencode, urlsplit

from django.utils.http import url_has_allowed_host_and_scheme

NAME = "von"


def von(request) -> str:
    """Die Adresse, von der man kam – nur eine Adresse dieser Installation, sonst leer."""
    wert = request.GET.get(NAME) or request.POST.get(NAME) or ""
    if not wert.startswith("/") or wert.startswith("//") or "\\" in wert:
        return ""
    if not url_has_allowed_host_and_scheme(wert, allowed_hosts=None):
        return ""
    return wert


def pfad(request) -> str:
    """Der Pfad der Herkunft ohne Angaben hinter dem Fragezeichen (für das Menü), sonst leer."""
    return urlsplit(von(request)).path


def anhaengen(adresse: str, herkunft: str) -> str:
    """``adresse`` mit ``?von=herkunft`` – unverändert, wenn es keine Herkunft gibt."""
    if not herkunft:
        return adresse
    return f"{adresse}{'&' if '?' in adresse else '?'}{urlencode({NAME: herkunft})}"
