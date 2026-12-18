"""Die Hinweise über der Umsatzliste: doppelte Spenden, eindeutige Spenden, offene Eingänge mit
„Spende“ im Verwendungszweck.

Das Prüfen dauert bei vielen Umsätzen. Das letzte Ergebnis wird deshalb gemerkt und sofort
angezeigt (mit „Stand“); neu geprüft wird nur auf „Erneut prüfen“, wenn neue Umsätze
dazugekommen sind (Abruf, Datei, Barkasse), nach dem Übernehmen vieler Spenden auf einmal oder
wenn der Stand älter als ``GUELTIG`` ist – nicht nach jeder einzelnen Spende. Die Seiten hinter
den Hinweisen prüfen ohnehin frisch.

Ausnahme: Wie viele offene Eingänge „Spende“ im Verwendungszweck haben, ist schnell gezählt und
steht deshalb immer frisch da – ist der letzte erledigt, verschwindet der Hinweis sofort. Hat sich
die Zahl geändert, gilt auch der Rest als veraltet."""

import datetime as dt

from django.core.cache import cache
from django.db.models import Max
from django.utils import timezone

SCHLUESSEL = "bank-hinweise"
GUELTIG = dt.timedelta(hours=1)


def _neuester() -> int:
    from apps.bank.models import Umsatz

    return Umsatz.objects.aggregate(m=Max("pk"))["m"] or 0


def pruefen() -> dict:
    """Prüft neu und merkt sich das Ergebnis."""
    from apps.bank import auswahl, doppelte
    from apps.bank import spenden as bankspenden

    neuester = _neuester()
    stand = {
        "doppelte": len(doppelte.paare()),
        "eindeutige": len(bankspenden.eindeutige(200)),
        "mit_wort": auswahl.offene().count(),
        "zeit": timezone.now(),
        "neuester": neuester,
    }
    cache.set(SCHLUESSEL, stand, None)
    return stand


def gemerkt() -> dict | None:
    """Das zuletzt gemerkte Ergebnis mit ``veraltet`` – oder None, wenn noch nie geprüft wurde."""
    stand = cache.get(SCHLUESSEL)
    if not stand:
        return None
    from apps.bank import auswahl

    stand = dict(stand)
    mit_wort = auswahl.offene().count()
    stand["veraltet"] = (
        stand.get("veraltet", False)
        or timezone.now() - stand["zeit"] > GUELTIG
        or _neuester() != stand["neuester"]
        or mit_wort != stand["mit_wort"]
    )
    stand["mit_wort"] = mit_wort
    return stand


def veraltet() -> None:
    """Nach dem Übernehmen vieler Spenden auf einmal: beim nächsten Öffnen der Liste neu prüfen –
    bis dahin bleibt das alte Ergebnis sichtbar."""
    stand = cache.get(SCHLUESSEL)
    if stand:
        cache.set(SCHLUESSEL, dict(stand, veraltet=True), None)
