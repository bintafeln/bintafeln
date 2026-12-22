"""Einen Kontoumsatz auf mehrere Kategorien aufteilen (ADR 0247): eine Rechnung über
Lebensmittel und Reinigungsmittel, ein Einkauf für zwei Zwecke. Jeder Teil zählt in den Summen,
im Filter und im DATEV-Export mit seinem eigenen Betrag bei seiner Kategorie.

``Umsatz.kategorie`` bleibt die Kategorie des größten Teils – alles, was nur eine Kategorie kennt
(Lernen, Personalkosten, die Spalte in der Liste), arbeitet damit weiter. Wer dem Umsatz wieder
eine einzige Kategorie gibt, hebt die Aufteilung auf (``kategorien.setzen()``).

Ein Teil kann statt einer Kategorie eine Spende sein (Nachtrag zu ADR 0247): 100 € Spende und
50 € Mitgliedsbeitrag in einer Überweisung. Der Teil steht zunächst ohne Spender da; wer gespendet
hat, wird wie bei jedem Eingang auf der Seite „Als Spende“ gewählt (``spenden.teil_uebernehmen()``).
Solange ein Teil Spende ist, lässt sich der Umsatz nur über diese Aufteilung ändern.

Auch der ganze Betrag kann aus Spenden bestehen: eine Bareinzahlung, in der die Spenden mehrerer
Personen stecken. Dann gibt es nur Spendenteile (mindestens zwei), der Umsatz selbst hat keine
Kategorie und gilt als entschieden.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.bank.dienst import BankFehler
from apps.bank.models import Kategorieteil, Umsatz

NULL = Decimal("0.00")
ZEILEN_MAX = 20
SPENDE = "spende"  # in der Maske statt einer Kategorie gewählt
SPERRE = ("Ein Teil dieses Umsatzes ist eine Spende. Bitte zuerst über „ändern“ die Aufteilung "
          "aufheben.")  # fmt: skip


def aufteilbar(umsatz: Umsatz, sammelteile: bool | None = None,
               personen: bool | None = None) -> bool:  # fmt: skip
    """Nur gewöhnliche Einnahmen und Ausgaben: keine Spende, keine Sammellastschrift, keine
    Umbuchung, keine PayPal-Gebühr (die hat ihre Kategorie von selbst) und nichts, was schon auf
    Personen aufgeteilt ist (ADR 0201). Die Liste der Umsätze weiß schon, ob es Sammelteile und
    Personalposten gibt, und gibt das mit – sonst fragte jede Zeile zweimal nach."""
    if not (
        umsatz.betrag
        and umsatz.stand != Umsatz.Stand.SPENDE
        and not umsatz.spende_id
        and not umsatz.umbuchung
        and not umsatz.ausgleich
        and not umsatz.gebuehr_zu_id
    ):
        return False
    if umsatz.teile.exists() if sammelteile is None else sammelteile:
        return False
    # schon auf Personen aufgeteilt (Gehalt, Krankenkasse): dabei bleibt es
    return not (umsatz.personalposten.exists() if personen is None else personen)


def teile(umsatz: Umsatz) -> list[Kategorieteil]:
    return list(umsatz.kategorieteile.select_related("kategorie__ober", "spende__adresse"))


def mit_spende(umsatz: Umsatz) -> bool:
    """Ob ein Teil dieses Umsatzes eine Spende ist."""
    return umsatz.kategorieteile.filter(ist_spende=True).exists()


def offener_spendenteil(umsatz: Umsatz) -> Kategorieteil | None:
    """Der erste Spendenteil, zu dem noch niemand als Spender gewählt ist."""
    return umsatz.kategorieteile.filter(ist_spende=True, spende__isnull=True).first()


def _bestaetigt_pruefen(spendenteile) -> None:
    for t in spendenteile:
        if t.spende_id and t.spende.bestaetigt:
            raise BankFehler(
                f"Für die Spende von {t.spende.adresse.name} über {_euro(abs(t.betrag))} gibt es "
                f"die Zuwendungsbestätigung Nr. {t.spende.bestaetigung.nummer}. Bitte zuerst die "
                "Bestätigung stornieren."
            )


def _spendenteil_entfernen(teil: Kategorieteil, benutzer) -> None:
    """Nimmt einen Spendenteil weg. Eine Spende, die beim Aufteilen entstanden ist, geht in den
    Papierkorb; eine nur zugeordnete bleibt in der Spendenliste."""
    from apps.core import papierkorb

    spende, angelegt = teil.spende, teil.spende_angelegt
    teil.delete()
    if spende is not None and angelegt and benutzer is not None:
        papierkorb.loeschen(benutzer, "Spende", f"{spende} ({spende.adresse})", spende,
                            recht="spenden.erfassen")  # fmt: skip


def _euro(betrag: Decimal) -> str:
    return f"{betrag:.2f} €".replace(".", ",")


def aufteilen(umsatz: Umsatz, zeilen: list[tuple[int | str, Decimal]], wer: str,
              benutzer=None) -> None:  # fmt: skip
    """Ersetzt die Aufteilung. ``zeilen``: (Kategorie oder ``SPENDE``, Betrag ohne Vorzeichen).
    Gespeichert wird nur bei mindestens zwei Teilen (auch zwei Spenden verschiedener Spender ohne
    jede Kategorie) und wenn die Summe auf den Cent stimmt. Spendenteile mit unverändertem Betrag
    behalten ihre Spende; fällt einer weg, geht seine Spende mit ``benutzer`` in den Papierkorb."""
    from apps.bank import kategorien

    if not aufteilbar(umsatz):
        raise BankFehler("Dieser Umsatz lässt sich nicht nach Kategorien aufteilen (Spende, "
                         "Umbuchung oder Gebühr).")  # fmt: skip
    vorhanden = teile(umsatz)
    erlaubt = {k.pk: k for k in kategorien.waehlbar()}
    for t in vorhanden:  # inzwischen abgeschaltete bleiben wählbar
        if t.kategorie_id:
            erlaubt.setdefault(t.kategorie_id, t.kategorie)
    summen: dict[int, Decimal] = defaultdict(Decimal)
    spenden: list[Decimal] = []
    for kategorie, betrag in zeilen:
        if kategorie != SPENDE and kategorie not in erlaubt:
            raise BankFehler("Bitte für jeden Betrag eine Kategorie wählen.")
        if betrag is None or betrag <= 0:
            raise BankFehler("Jeder Betrag muss größer als 0 sein.")
        if kategorie == SPENDE:
            spenden.append(betrag)  # jede Zeile eine eigene Spende (verschiedene Spender)
        else:
            summen[kategorie] += betrag
    if spenden and umsatz.betrag < 0:
        raise BankFehler("Nur ein Eingang kann eine Spende enthalten.")
    if len(spenden) == 1 and not summen:
        raise BankFehler("Ist der ganze Betrag die Spende einer Person, nehmen Sie „Als Spende“. "
                         "Zum Aufteilen braucht es mindestens zwei Zeilen.")  # fmt: skip
    if len(summen) + len(spenden) < 2:
        raise BankFehler("Zum Aufteilen braucht es mindestens zwei verschiedene Kategorien. "
                         "Für eine einzige wählen Sie die Kategorie direkt.")  # fmt: skip
    gesamt = sum(summen.values(), NULL) + sum(spenden, NULL)
    if gesamt != abs(umsatz.betrag):
        raise BankFehler(f"Die Beträge ergeben {_euro(gesamt)}, der Umsatz hat aber "
                         f"{_euro(abs(umsatz.betrag))}.")  # fmt: skip
    vorzeichen = -1 if umsatz.betrag < 0 else 1
    # die Kategorie des größten Teils (bei gleichen Beträgen die zuerst genannte); besteht alles
    # aus Spenden, hat der Umsatz keine
    haupt = max(summen, key=lambda k: (summen[k], -list(summen).index(k))) if summen else None
    with transaction.atomic():
        # Spendenteile mit demselben Betrag bleiben samt Spende – zuerst die mit gewähltem Spender
        alt = sorted((t for t in vorhanden if t.ist_spende), key=lambda t: t.spende_id is None)
        neue_spenden = []
        for betrag in spenden:
            gleich = next((t for t in alt if abs(t.betrag) == betrag), None)
            if gleich is not None:
                alt.remove(gleich)
            else:
                neue_spenden.append(betrag)
        _bestaetigt_pruefen(alt)
        for t in alt:
            _spendenteil_entfernen(t, benutzer)
        for t in vorhanden:
            if not t.ist_spende:
                t.delete()
        kategorien.setzen(umsatz, erlaubt[haupt] if haupt else None, wer, teile_lassen=True)
        if haupt is None and umsatz.stand == Umsatz.Stand.OFFEN:
            # nur Spenden: entschieden, auch ohne Kategorie – steht nicht mehr bei den offenen
            umsatz.stand = Umsatz.Stand.UEBERGANGEN
            umsatz.save(update_fields=["stand"])
        for k, b in summen.items():
            Kategorieteil.objects.create(umsatz=umsatz, kategorie_id=k, betrag=b * vorzeichen)
        for b in neue_spenden:
            Kategorieteil.objects.create(umsatz=umsatz, ist_spende=True, betrag=b)


def aufheben(umsatz: Umsatz, benutzer=None) -> None:
    """Nimmt die Aufteilung zurück; der Umsatz behält die Kategorie des größten Teils. Eine
    Spende, die beim Aufteilen entstanden ist, geht in den Papierkorb – nie eine bestätigte.
    Bestand alles aus Spenden, ist der Eingang danach wieder offen."""
    with transaction.atomic():
        alle = teile(umsatz)
        _bestaetigt_pruefen(t for t in alle if t.ist_spende)
        for t in alle:  # einzeln, damit das Protokoll es festhält
            if t.ist_spende:
                _spendenteil_entfernen(t, benutzer)
            else:
                t.delete()
        if (alle and all(t.ist_spende for t in alle) and umsatz.kategorie_id is None
                and umsatz.stand == Umsatz.Stand.UEBERGANGEN):  # fmt: skip
            umsatz.stand = Umsatz.Stand.OFFEN
            umsatz.save(update_fields=["stand"])


def nur_spenden(umsatz: Umsatz) -> bool:
    """Ob der Umsatz ganz auf Spenden aufgeteilt ist (keine Kategorie dabei)."""
    alle = list(umsatz.kategorieteile.all())
    return bool(alle) and all(t.ist_spende for t in alle)


def nur_spenden_q() -> Q:
    """Umsätze, die ganz auf Spenden aufgeteilt sind – für die Liste zählen sie als Spende, auch
    wenn ihr gespeicherter Stand „keine Spende“ heißt (der ganze Umsatz ist keine *eine* Spende)."""
    return Q(pk__in=Kategorieteil.objects.filter(ist_spende=True).values("umsatz_id")) & ~Q(
        pk__in=Kategorieteil.objects.filter(ist_spende=False).values("umsatz_id"))  # fmt: skip


def spenden_summe(umsaetze) -> Decimal:
    """Was in diesen Umsätzen als Teil Spende ist."""
    from django.db.models import Sum

    return (
        Kategorieteil.objects.filter(
            umsatz__in=umsaetze.order_by().values("pk"), ist_spende=True
        ).aggregate(s=Sum("betrag"))["s"]
        or NULL
    )


def summen(umsaetze, spendenteile: bool = True) -> dict[int | None, dict[str, Decimal]]:
    """Eingänge, Ausgänge und Saldo je Kategorie aus den Teilen der aufgeteilten Umsätze.
    Spendenteile stehen wie ganz übernommene Spenden ohne Kategorie da; wer Spenden eigens
    zählt (Finanzbericht), lässt sie mit ``spendenteile=False`` weg und nimmt
    ``spenden_summe()``."""
    from django.db.models import Q, Sum

    teile = Kategorieteil.objects.filter(umsatz__in=umsaetze.order_by().values("pk"))
    if not spendenteile:
        teile = teile.filter(ist_spende=False)
    zeilen = (
        teile.values("kategorie")
        .annotate(ein=Sum("betrag", filter=Q(betrag__gt=0)),
                  aus=Sum("betrag", filter=Q(betrag__lt=0)), summe=Sum("betrag"))
        .order_by()
    )  # fmt: skip
    return {z["kategorie"]: {"ein": z["ein"] or NULL, "aus": z["aus"] or NULL,
                             "summe": z["summe"] or NULL} for z in zeilen}  # fmt: skip


def mit_kategorie(kategorie_pk: int):
    """Die Umsätze, von denen ein Teil in dieser Kategorie oder einer Unterkategorie steht."""
    from django.db.models import Q

    return Kategorieteil.objects.filter(
        Q(kategorie_id=kategorie_pk) | Q(kategorie__ober_id=kategorie_pk)
    ).values("umsatz_id")


def text(umsatz: Umsatz) -> str:
    """„Lebensmittel 300,00; Reinigung 93,60“ – für den Export."""
    return "; ".join(
        ("Spende" if t.ist_spende else t.kategorie.voll if t.kategorie else "ohne Kategorie")
        + " " + _euro(abs(t.betrag))[:-2]
        for t in umsatz.kategorieteile.all()
    )  # fmt: skip
