"""Kategorien der Kontoumsätze (ADR 0195): wofür ein Umsatz war – Einkäufe, Gehälter,
Versicherung … –, damit er sich leichter finden und zusammenzählen lässt.

Eine Kategorie setzt ein Mensch; sie gilt sofort auch für alle weiteren Umsätze mit demselben
Empfänger bzw. Auftraggeber ohne Kategorie (``gleiche_setzen()``). bintafeln lernt daraus: Ein
neuer Umsatz mit demselben Namen und in dieselbe Richtung bekommt beim Abruf die Kategorie des
letzten eingeordneten (``kategorie_gelernt``), sichtbar und jederzeit änderbar. Nicht an der IBAN:
Über dasselbe Konto laufen auch Umbuchungen und Parallelbuchungen.
"""

from django.db.models import Q, Sum
from django.utils import timezone

from apps.bank.models import Kategorie, Umsatz


def waehlbar(dazu: Kategorie | None = None) -> list[Kategorie]:
    """Aktive Kategorien; eine schon gesetzte, inzwischen abgeschaltete bleibt wählbar."""
    liste = list(Kategorie.objects.filter(aktiv=True).select_related("ober"))
    if dazu is not None and dazu not in liste:
        liste.append(dazu)
    return liste


def neu_anlegen(text: str) -> Kategorie:
    """Kategorie aus der Auswahl heraus anlegen (Suchfeld der Kontoumsätze). „Ober › Unter“ oder
    „Ober > Unter“ legt eine Unterkategorie einer vorhandenen Kategorie an. Fehler als
    ``ValueError`` mit einem Satz für die Oberfläche."""
    from apps.bank.forms import KategorieForm

    teile = [" ".join(t.split()) for t in text.replace("›", ">").split(">")]
    if len(teile) > 2 or not all(teile):
        raise ValueError("Bitte einen Namen eintragen – für eine Unterkategorie „Ober › Unter“.")
    ober = None
    if len(teile) == 2:
        ober = Kategorie.objects.filter(name__iexact=teile[0], ober__isnull=True).first()
        if ober is None:
            raise ValueError(f"Die Kategorie „{teile[0]}“ gibt es nicht (oder sie ist selbst "
                             "eine Unterkategorie).")  # fmt: skip
    form = KategorieForm({"name": teile[-1], "ober": ober.pk if ober else "", "aktiv": "on"})
    if not form.is_valid():
        raise ValueError(" ".join(f for fehler in form.errors.values() for f in fehler))
    return form.save()


def _abc(text: str) -> str:
    """Schlüssel fürs Alphabet: Groß/klein egal, „Müll“ wie „Mull“."""
    import unicodedata

    zerlegt = unicodedata.normalize("NFKD", text.casefold())
    return "".join(z for z in zerlegt if not unicodedata.combining(z)).replace("ß", "ss")


def alphabetisch_ordnen() -> int:
    """Setzt die Reihenfolge aller Kategorien nach dem Alphabet; Unterkategorien stehen, ebenfalls
    alphabetisch, direkt nach ihrer übergeordneten Kategorie. Liefert die Zahl der Kategorien."""
    liste = list(Kategorie.objects.select_related("ober"))
    liste.sort(key=lambda k: (_abc(k.ober.name), 1, _abc(k.name)) if k.ober_id
               else (_abc(k.name), 0, ""))  # fmt: skip
    for i, k in enumerate(liste, start=1):
        k.reihenfolge = i
    Kategorie.objects.bulk_update(liste, ["reihenfolge"])
    return len(liste)


def _richtung(umsatz: Umsatz) -> Q:
    return Q(betrag__gt=0) if umsatz.betrag > 0 else Q(betrag__lt=0)


def _empfaenger(umsatz: Umsatz) -> str:
    """Der Empfänger bzw. Auftraggeber laut Bank, ohne Unterschiede bei Groß-/Kleinschreibung und
    Leerzeichen – daran hängt die Kategorie, nicht an der IBAN: Dieselbe Krankenkasse, derselbe
    Laden ist fast immer dieselbe Kategorie, ein Konto dagegen nimmt auch Umbuchungen u. Ä. auf."""
    return " ".join((umsatz.name or "").split())


def _nicht_zu_lernen(umsatz: Umsatz) -> bool:
    """Ohne Namen oder bei Umbuchungen zwischen eigenen Konten wird nichts übertragen."""
    from apps.bank import spenden

    return not _empfaenger(umsatz) or spenden.umbuchung(umsatz)


def gleiche(umsatz: Umsatz):
    """Andere Umsätze ohne Kategorie mit demselben Empfänger bzw. Auftraggeber und in dieselbe
    Richtung – sie bekommen dieselbe Kategorie."""
    if _nicht_zu_lernen(umsatz):
        return Umsatz.objects.none()
    # Eingänge mit „Spende“ im Verwendungszweck nie mit einordnen – über die entscheidet ein Mensch
    return (Umsatz.objects.filter(_richtung(umsatz), name__iexact=_empfaenger(umsatz),
                                  kategorie__isnull=True)
            .exclude(pk=umsatz.pk).exclude(betrag__gt=0, zweck__icontains="spende"))  # fmt: skip


def setzen(umsatz: Umsatz, kategorie: Kategorie | None, wer: str,
           teile_lassen: bool = False) -> None:  # fmt: skip
    """Setzt (oder löscht) die Kategorie von Hand. Ein offener Umsatz mit Kategorie ist keine
    Spende und verschwindet aus der Liste der offenen („übergangen“). Ist ein Teil des Umsatzes
    eine Spende, geht das nur über ``aufteilen`` (das ``teile_lassen`` setzt)."""
    if not teile_lassen:
        from apps.bank import aufteilen
        from apps.bank.dienst import BankFehler

        if aufteilen.mit_spende(umsatz):
            raise BankFehler(aufteilen.SPERRE)
        for teil in umsatz.kategorieteile.all():  # eine einzige Kategorie hebt die Aufteilung auf
            teil.delete()
    felder = ["kategorie", "kategorie_gelernt", "bearbeitet_von", "bearbeitet_am"]
    umsatz.kategorie, umsatz.kategorie_gelernt = kategorie, False
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    if kategorie is not None and umsatz.stand == Umsatz.Stand.OFFEN:
        umsatz.stand = Umsatz.Stand.UEBERGANGEN
        felder.append("stand")
    elif kategorie is None and umsatz.stand == Umsatz.Stand.UEBERGANGEN and umsatz.betrag > 0:
        # Kategorie entfernt: wieder offen, damit er neu entschieden wird (z. B. doch Spende)
        umsatz.stand = Umsatz.Stand.OFFEN
        felder.append("stand")
    umsatz.save(update_fields=felder)


def gleiche_setzen(umsatz: Umsatz, wer: str) -> int:
    """Gibt allen ``gleiche()`` die Kategorie dieses Umsatzes; liefert die Anzahl."""
    if umsatz.kategorie_id is None:
        return 0
    anzahl = 0
    for anderer in gleiche(umsatz):
        setzen(anderer, umsatz.kategorie, wer)
        anzahl += 1
    return anzahl


def lernen(umsaetze) -> int:
    """Gibt neuen Umsätzen ohne Kategorie die Kategorie des letzten eingeordneten Umsatzes vom
    selben Empfänger in dieselbe Richtung (z. B. jeden Monat dieselbe Miete, dieselbe Erstattung).
    Damit gelten sie als erledigt – außer ein Eingang trägt „Spende“ im Verwendungszweck: Der
    bleibt offen, damit keine Spende übersehen wird."""
    from apps.bank import lastschrift_eingang

    anzahl, laeufe = 0, lastschrift_eingang.offene_laeufe()
    # ganz auf Spenden aufgeteilte Umsätze haben mit Absicht keine Kategorie
    for umsatz in umsaetze.filter(kategorie__isnull=True, kategorieteile__isnull=True).exclude(
        name=""
    ):
        # die Sammelbuchung eingereichter Lastschriften bleibt offen, bis sie zugeordnet ist
        if _nicht_zu_lernen(umsatz) or lastschrift_eingang.passende(umsatz, laeufe):
            continue
        vorbild = (Umsatz.objects.filter(_richtung(umsatz), name__iexact=_empfaenger(umsatz),
                                         kategorie__isnull=False)
                   .exclude(pk=umsatz.pk).order_by("-datum", "-pk").first())  # fmt: skip
        if vorbild is None:
            continue
        umsatz.kategorie, umsatz.kategorie_gelernt = vorbild.kategorie, True
        felder = ["kategorie", "kategorie_gelernt"]
        spende = umsatz.betrag > 0 and "spende" in (umsatz.zweck or "").lower()
        if not spende and umsatz.stand == Umsatz.Stand.OFFEN:
            umsatz.stand = Umsatz.Stand.UEBERGANGEN
            felder.append("stand")
        umsatz.save(update_fields=felder)
        anzahl += 1
    return anzahl


def _voll(z: dict) -> str:
    if not z["kategorie__name"]:
        return "ohne Kategorie"
    ober = z["kategorie__ober__name"]
    return f"{ober} › {z['kategorie__name']}" if ober else z["kategorie__name"]


def summen(umsaetze, spendenteile: bool = True) -> list[dict]:
    """Eingänge, Ausgänge und Saldo je Kategorie (ohne Kategorie zuletzt), größte Bewegung oben.
    Umbuchungen zwischen eigenen Konten zählen nicht mit; aufgeteilte Umsätze zählen mit jedem
    Teil bei dessen Kategorie (ADR 0247)."""
    from apps.bank import aufteilen

    umsaetze = umsaetze.order_by().filter(umbuchung=False)
    zeilen = (
        umsaetze.filter(kategorieteile__isnull=True)
        .values("kategorie", "kategorie__name", "kategorie__ober__name")
        .annotate(
            ein=Sum("betrag", filter=Q(betrag__gt=0)),
            aus=Sum("betrag", filter=Q(betrag__lt=0)),
            summe=Sum("betrag"),
        )
    )
    liste = [{"pk": z["kategorie"], "name": _voll(z),
              "ein": z["ein"] or 0, "aus": z["aus"] or 0, "summe": z["summe"] or 0}
             for z in zeilen]  # fmt: skip
    teile = aufteilen.summen(umsaetze, spendenteile)
    if teile:
        je_pk = {z["pk"]: z for z in liste}
        namen = {k.pk: k.voll for k in Kategorie.objects.filter(pk__in=[p for p in teile if p])
                 .select_related("ober")}  # fmt: skip
        for pk, werte in teile.items():
            z = je_pk.get(pk)
            if z is None:
                z = je_pk[pk] = {"pk": pk, "name": namen.get(pk, "ohne Kategorie"),
                                 "ein": 0, "aus": 0, "summe": 0}  # fmt: skip
                liste.append(z)
            for feld in ("ein", "aus", "summe"):
                z[feld] += werte[feld]
    return sorted(liste, key=lambda z: (z["pk"] is None, -(z["ein"] - z["aus"])))


def hindernis(umsatz: Umsatz) -> str:
    """Warum dieser Umsatz beim Einordnen vieler auf einmal ausgelassen wird ("" = keiner)."""
    if umsatz.spende_id or umsatz.stand == Umsatz.Stand.SPENDE:
        return "mit Spende"
    if umsatz.teile.exists():
        return "auf Spenden-Abos aufgeteilt"
    if umsatz.kategorieteile.filter(ist_spende=True).exists():
        return "mit Spende"
    if umsatz.personalposten.exists():
        return "mit Personalkosten"
    return ""


def viele_setzen(umsaetze, wahl: Kategorie | str, wer: str) -> tuple[int, dict[str, int]]:
    """Gibt den angehakten Umsätzen dieselbe Kategorie (oder macht sie mit ``umbuchungen.WAHL``
    zur Umbuchung). Umsätze mit Spende, Aufteilung auf Spenden-Abos oder Personalkosten bleiben,
    wie sie sind. Liefert die Zahl der geänderten und die ausgelassenen je Grund."""
    from apps.bank import umbuchungen

    geaendert, ausgelassen = 0, {}
    for umsatz in umsaetze:
        grund = hindernis(umsatz)
        if grund:
            ausgelassen[grund] = ausgelassen.get(grund, 0) + 1
            continue
        if wahl == umbuchungen.WAHL:
            if not umsatz.umbuchung:
                umbuchungen.setzen(umsatz, wer)
        else:
            if umsatz.umbuchung:
                umbuchungen.aufheben(umsatz, wer)  # doch keine Umbuchung
                umsatz.refresh_from_db()
            setzen(umsatz, wahl, wer)
        geaendert += 1
    return geaendert, ausgelassen
