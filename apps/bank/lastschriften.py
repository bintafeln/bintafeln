"""SEPA-Lastschriften (ADR 0199): Grundlagen – Gläubiger-ID und Mandatsreferenz.

Eingereicht wird später wie der Abruf über den Bank-Dienst (AqBanking, ADR 0186); bintafeln selbst
spricht nie mit der Bank."""

from __future__ import annotations

import re

_GLAEUBIGER = re.compile(r"[A-Z]{2}\d{2}[A-Z0-9]{3}[A-Z0-9]{1,28}")


def glaeubiger_id_gueltig(wert: str) -> bool:
    """Prüfziffer der Gläubiger-ID (wie bei der IBAN, aber ohne die drei Zeichen der
    Geschäftsbereichskennung an Stelle 5–7)."""
    wert = "".join((wert or "").split()).upper()
    if not _GLAEUBIGER.fullmatch(wert):
        return False
    kennung = wert[7:] + wert[:4]
    return int("".join(str(int(z, 36)) for z in kennung)) % 97 == 1


def mandatsreferenz_vorschlag(adresse) -> str:
    """Eine neue, noch nicht vergebene Mandatsreferenz für eine Adresse: „BT-<Adressnummer>“,
    bei Bedarf mit laufender Nummer („BT-2045-2“)."""
    from apps.adressen.models import Bankverbindung

    basis = f"BT-{adresse.nummer or adresse.pk}"
    vorschlag, n = basis, 1
    while (
        Bankverbindung.objects.filter(mandatsreferenz=vorschlag).exclude(adresse=adresse).exists()
    ):
        n += 1
        vorschlag = f"{basis}-{n}"
    return vorschlag
