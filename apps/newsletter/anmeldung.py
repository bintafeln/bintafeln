"""Newsletter selbst bestellen (ADR 0294): öffentliche Seite mit einem Feld für die
E-Mail-Adresse. In die Liste kommt die Adresse erst, wenn die Person den Link aus der
Bestätigungsmail geöffnet und dort den Knopf gedrückt hat – vorher wird nichts gespeichert."""

from django.core import signing
from django.core.cache import cache
from django.urls import reverse
from django.utils.html import escape

from apps.core import mail
from apps.newsletter import liste
from apps.newsletter.models import Empfaenger

_SALZ = "newsletter-anmelden"
GILT_TAGE = 7
# Drosseln: Die Seite verschickt Mails an beliebige Adressen und darf niemanden zuschütten.
JE_ADRESSE_AM_TAG = 1
JE_BESUCHER_JE_STUNDE = 5
ALLE_JE_STUNDE = 60


class Gedrosselt(Exception):
    pass


def marke(email: str, name: str = "") -> str:
    return signing.dumps({"e": email.strip().lower(), "n": name.strip()[:150]}, salt=_SALZ)


def aus_marke(wert: str) -> tuple[str, str] | None:
    """(E-Mail, Name) aus dem Link – ``None``, wenn er gefälscht oder älter als GILT_TAGE ist."""
    try:
        d = signing.loads(wert, salt=_SALZ, max_age=GILT_TAGE * 86400)
    except signing.BadSignature:
        return None
    return (d.get("e", ""), d.get("n", "")) if isinstance(d, dict) and d.get("e") else None


def _zaehlen(schluessel: str, hoechstens: int, sekunden: int) -> bool:
    """``True``, solange unter diesem Schlüssel noch etwas frei ist (und zählt dann mit)."""
    bisher = cache.get(schluessel, 0)
    if bisher >= hoechstens:
        return False
    cache.set(schluessel, bisher + 1, sekunden)
    return True


def anfragen(email: str, name: str, besucher: str, basis: str) -> bool:
    """Schickt die Bestätigungsmail. ``False``, wenn diese Adresse heute schon eine bekommen
    hat (die Seite sagt dann dasselbe wie sonst – sie verrät nie, ob eine Adresse bekannt ist).
    ``Gedrosselt``, wenn von diesem Besucher oder insgesamt zu viele Anfragen kommen."""
    email = email.strip().lower()
    if not _zaehlen(f"newsletter-anmelden-ip:{besucher}", JE_BESUCHER_JE_STUNDE, 3600):
        raise Gedrosselt
    if cache.get(f"newsletter-anmelden-an:{email}", 0) >= JE_ADRESSE_AM_TAG:
        return False
    if not _zaehlen("newsletter-anmelden-alle", ALLE_JE_STUNDE, 3600):
        raise Gedrosselt
    _zaehlen(f"newsletter-anmelden-an:{email}", JE_ADRESSE_AM_TAG, 86400)
    from apps.core.models import TafelEinstellungen

    tafel = TafelEinstellungen.laden().name or "Tafel"
    adresse = basis.rstrip("/") + reverse("newsletter:bestaetigen", args=[marke(email, name)])
    betreff = f"Newsletter der {tafel}: bitte bestätigen"
    saetze = [
        f"jemand hat diese E-Mail-Adresse für den Newsletter der {tafel} eingetragen.",
        "Wenn Sie das waren, bestätigen Sie bitte über diesen Link:",
        f"Der Link gilt {GILT_TAGE} Tage. Wenn Sie den Newsletter nicht bestellt haben, müssen "
        "Sie nichts tun – Sie bekommen dann keine weitere Mail von uns.",
    ]
    text = f"Guten Tag,\n\n{saetze[0]} {saetze[1]}\n\n{adresse}\n\n{saetze[2]}\n\n{tafel}"
    inhalt = (
        f"<p>Guten Tag,</p><p>{escape(saetze[0])} {escape(saetze[1])}</p>"
        f'<p><a href="{escape(adresse)}">Newsletter bestellen</a></p>'
        f"<p>{escape(saetze[2])}</p>"
    )
    ganz, bilder = mail.gestaltet(inhalt, betreff)
    mail.senden(betreff, text, [email], html=ganz, bilder=bilder, art="newsletter")
    return True


def bestaetigen(email: str, name: str = "") -> Empfaenger:
    """Trägt die bestätigte Adresse ein. Steht sie schon in der Liste, kommt nur „selbst
    angemeldet“ dazu; eine frühere Abbestellung hebt die eigene Anmeldung auf."""
    e, neu = Empfaenger.objects.get_or_create(
        email=email.strip().lower(), defaults={"name": name, "selbst": True}
    )
    if not neu:
        if not e.selbst or (name and not e.name):
            e.selbst, e.name = True, e.name or name
            e.save(update_fields=["selbst", "name"])
        liste.anmelden(e)
    return e
