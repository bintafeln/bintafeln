"""PayPal-Gebühren (ADR 0209): Die Gebühr ist eine eigene Buchung (sonst stimmte der Kontostand
nicht), hängt aber an ihrer Zahlung und ist von selbst als „PayPal-Gebühren“ eingeordnet. Die
Zahlung behält den vollen Betrag – über ihn wird die Zuwendungsbestätigung ausgestellt.
"""

from __future__ import annotations

from apps.bank.models import Bankkonto, Bankzugang, Kategorie, Umsatz

KENNUNG = "paypal_gebuehr"
# So schreibt der Dienst die Gebühr: „Gebühr zu PayPal <Nummer>“; die Zahlung endet auf
# „PayPal <Nummer>“
ANFANG = "Gebühr zu PayPal "


def kategorie() -> Kategorie | None:
    """Die Kategorie für PayPal-Gebühren – an der Kennung erkannt, auch wenn sie umbenannt ist."""
    return Kategorie.objects.filter(kennung=KENNUNG).first()


def zuordnen(konto: Bankkonto | None = None) -> int:
    """Hängt Gebühren, die noch für sich stehen, an ihre Zahlung und ordnet sie ein; liefert, wie
    viele es waren. Eine von Hand gesetzte Kategorie bleibt."""
    offen = Umsatz.objects.filter(
        konto__zugang__art=Bankzugang.Art.PAYPAL, gebuehr_zu__isnull=True, betrag__lt=0,
        zweck__startswith=ANFANG,
    )  # fmt: skip
    if konto is not None:
        offen = offen.filter(konto=konto)
    ziel, anzahl = kategorie(), 0
    for gebuehr in offen:
        nummer = gebuehr.zweck[len(ANFANG) :].strip()
        zahlung = (Umsatz.objects.filter(konto_id=gebuehr.konto_id,
                                         zweck__endswith=f"PayPal {nummer}")
                   .exclude(zweck__startswith=ANFANG).order_by("pk").first())  # fmt: skip
        if zahlung is None or not nummer:
            continue
        gebuehr.gebuehr_zu = zahlung
        if gebuehr.kategorie_id is None and ziel is not None:
            gebuehr.kategorie = ziel
        gebuehr.save(update_fields=["gebuehr_zu", "kategorie"])
        anzahl += 1
    return anzahl
