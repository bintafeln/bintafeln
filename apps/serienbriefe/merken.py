"""Die zuletzt gewählte Vorlage je Stelle im Programm und je Konto merken.

Überall, wo eine Serienbrief-Vorlage in einem Auswahlmenü gewählt wird (Dankesbrief zur
Zuwendungsbestätigung, Einladung zur Jahreshauptversammlung, Text zur Sonderaktion …), steht beim
nächsten Mal wieder die Wahl vom letzten Mal – niemand muss sie neu suchen. Gemerkt wird je
``ort`` (eine kurze Kennung der Stelle) in ``Benutzer.listen_spalten_aus`` unter
``serienbrief:vorlage``; „Werkseinstellungen“ des Kontos vergessen es wieder.
"""

from apps.serienbriefe.models import Vorlage

SCHLUESSEL = "serienbrief:vorlage"
OHNE = "0"  # ausdrücklich „ohne Vorlage“ gewählt
# Die Stellen mit einem Auswahlmenü – nur für sie nimmt ``views.vorlage_merken`` eine Wahl an
ORTE = {"serienbrief", "einladung", "sonderaktion", "dank", "spende-geld", "spende-sach",
        "sammel-email", "sammel-brief"}  # fmt: skip


def gemerkt(benutzer, ort: str) -> str:
    """Die Wahl vom letzten Mal: die Nummer der Vorlage als Text, ``OHNE`` oder ``""`` (nichts
    gemerkt – auch, wenn es die gemerkte Vorlage nicht mehr gibt)."""
    daten = (getattr(benutzer, "listen_spalten_aus", None) or {}).get(SCHLUESSEL)
    wert = str(daten.get(ort, "")) if isinstance(daten, dict) else ""
    if wert == OHNE:
        return OHNE
    if wert.isdigit() and Vorlage.objects.filter(pk=wert).exists():
        return wert
    return ""


def vorlage(benutzer, ort: str, sonst=None):
    """Die gemerkte Vorlage; ``None`` bei gemerktem „ohne“; ohne Gemerktes ``sonst``."""
    wert = gemerkt(benutzer, ort)
    if wert == OHNE:
        return None
    return Vorlage.objects.get(pk=wert) if wert else sonst


def merken(benutzer, ort: str, wert) -> None:
    """Merkt die Wahl (Vorlage, ihre Nummer, ``OHNE`` oder ``None`` = ohne) für das nächste Mal."""
    if isinstance(wert, Vorlage):
        wert = wert.pk
    wert = OHNE if wert in (None, "") else str(wert)
    if not wert.isdigit() or not getattr(benutzer, "pk", None):
        return
    alle = dict(getattr(benutzer, "listen_spalten_aus", None) or {})
    daten = dict(alle.get(SCHLUESSEL) or {}) if isinstance(alle.get(SCHLUESSEL), dict) else {}
    if daten.get(ort) == wert:
        return
    daten[ort] = wert
    alle[SCHLUESSEL] = daten
    benutzer.listen_spalten_aus = alle
    benutzer.save(update_fields=["listen_spalten_aus"])
