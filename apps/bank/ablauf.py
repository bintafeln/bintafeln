"""Regeln des Moduls „Kontoumsätze“ (ADR 0187): Bankzugang einrichten, Umsätze abholen und
einlesen. Jede Funktion bekommt den ``Bankzugang``; die Ansichten laden ihn nur für das Konto,
dem er gehört (``eigener()``) – niemand sonst kann damit etwas auslösen.
"""

import datetime as dt
import hashlib
import re
import time
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.bank import dienst
from apps.bank.dienst import BankFehler
from apps.bank.models import Abruf, BankEinstellungen, Bankkonto, Bankzugang, Umsatz
from apps.core import geheimnis

UEBERLAPPUNG = 3  # Tage: so weit greift ein Abruf vor den letzten zurück (Nachbuchungen)
NACHTS_WARTEN = 240  # Sekunden, die der automatische Abruf auf den Dienst wartet


def eigener(benutzer, pk) -> Bankzugang:
    """Der Zugang ``pk`` – nur, wenn er diesem Konto gehört; sonst „nicht gefunden“."""
    return get_object_or_404(Bankzugang, pk=pk, benutzer=benutzer)


def pin_von(zugang: Bankzugang, eingabe: str = "") -> str:
    """Die PIN für einen Auftrag: die eingegebene, sonst die gespeicherte."""
    if eingabe:
        return eingabe
    if zugang.pin_verschluesselt:
        pin = geheimnis.entschluesseln(zugang.pin_verschluesselt)
        if pin:
            return pin
        raise BankFehler("Die gespeicherte PIN ist nicht mehr lesbar; bitte neu eintragen.")
    raise BankFehler("Bitte die PIN eingeben.")


def pin_speichern(zugang: Bankzugang, pin: str) -> None:
    """Speichert die PIN verschlüsselt; leer löscht sie und schaltet den nächtlichen Abruf aus.
    Bei PayPal gibt es keine PIN: der Schlüssel bleibt."""
    if zugang.paypal:
        return
    zugang.pin_verschluesselt = geheimnis.verschluesseln(pin) if pin else ""
    if not pin:
        zugang.naechtlich = False
    zugang.save(update_fields=["pin_verschluesselt", "naechtlich", "geaendert_am"])


# --- Einrichten -----------------------------------------------------------------------------


def verbinden(zugang: Bankzugang, pin: str) -> None:
    """Schritt 1: Zugang im Dienst anlegen und die Bank nach ihren TAN-Verfahren fragen."""
    dienst.auftrag(
        "einrichten", zugang.kennung, blz=zugang.blz, adresse=zugang.adresse,
        anmeldename=zugang.anmeldename, kunde=zugang.kunde, pin=pin_von(zugang, pin),
    )  # fmt: skip
    zugang.stand, zugang.verfahren = Bankzugang.Stand.NEU, ""
    zugang.save(update_fields=["stand", "verfahren", "geaendert_am"])


def paypal_verbinden(zugang: Bankzugang, secret: str = "") -> None:
    """PayPal über die REST-API (ADR 0207): Der Dienst meldet sich mit Client-ID und Secret an und
    prüft, ob die Umsätze lesbar sind – das ist zugleich „Verbindung testen“. Das Secret liegt
    verschlüsselt bei bintafeln (wie eine gespeicherte PIN) und wird nie angezeigt; ohne neues
    Secret gilt das gespeicherte."""
    if secret:
        zugang.pin_verschluesselt = geheimnis.verschluesseln(secret)
        zugang.save(update_fields=["pin_verschluesselt", "geaendert_am"])
    dienst.auftrag("paypal", zugang.kennung, **_paypal_angaben(zugang))
    if not zugang.eingerichtet:
        zugang.stand, zugang.verfahren = Bankzugang.Stand.NEU, ""
        zugang.save(update_fields=["stand", "verfahren", "geaendert_am"])


def _paypal_angaben(zugang: Bankzugang) -> dict:
    return {"client_id": zugang.anmeldename, "pin": pin_von(zugang, ""),
            "umgebung": "sandbox" if zugang.sandbox else "live"}  # fmt: skip


def _paypal_konto(zugang: Bankzugang, ergebnis: dict) -> None:
    """Ein PayPal-Zugang hat genau ein Konto; es wird ohne Auswahl übernommen. Ein schon
    vorhandenes bleibt (mit seinen Umsätzen), auch wenn der Zugang neu verbunden wird."""
    konten = ergebnis.get("konten") or []
    if not konten:
        return
    konto = zugang.konten.order_by("pk").first()
    if konto is None:
        Bankkonto.objects.create(zugang=zugang, aq_id=konten[0]["id"], nummer="PayPal",
                                 bezeichnung=zugang.name[:80])  # fmt: skip
    elif konto.aq_id != konten[0]["id"]:
        konto.aq_id = konten[0]["id"]
        konto.save(update_fields=["aq_id"])
    zugang.stand, zugang.freigabe_noetig = Bankzugang.Stand.FERTIG, False
    zugang.save(update_fields=["stand", "freigabe_noetig", "geaendert_am"])
    dienst.auftrag("fertig", zugang.kennung)


def verfahren_waehlen(zugang: Bankzugang, nummer: str, pin: str) -> None:
    """Schritt 2: TAN-Verfahren setzen, anmelden (Freigabe in der App) und die Konten holen."""
    s = dienst.stand(zugang.kennung)
    angeboten = {v["nummer"] for v in s.get("ergebnis", {}).get("verfahren", []) if v["verfuegbar"]}
    if angeboten and nummer not in angeboten:
        raise BankFehler("Dieses TAN-Verfahren bietet die Bank für Sie nicht an.")
    if not angeboten and nummer != zugang.verfahren:
        raise BankFehler("Bitte den Zugang noch einmal mit der Bank verbinden.")
    dienst.auftrag("konten", zugang.kennung, verfahren=nummer, pin=pin_von(zugang, pin))
    zugang.verfahren = nummer
    zugang.save(update_fields=["verfahren", "geaendert_am"])


def konten_neu_holen(zugang: Bankzugang, pin: str) -> None:
    """Die Kontenliste noch einmal holen, um die Auswahl zu ändern."""
    if not zugang.verfahren:
        raise BankFehler("Bitte den Zugang zuerst mit der Bank verbinden.")
    dienst.auftrag("konten", zugang.kennung, verfahren=zugang.verfahren, pin=pin_von(zugang, pin))
    zugang.stand = Bankzugang.Stand.VERFAHREN
    zugang.save(update_fields=["stand", "geaendert_am"])


def konten_waehlen(zugang: Bankzugang, gewaehlt: dict[str, str]) -> None:
    """Schritt 3: Speichert nur die gewählten Konten (``{Kennung: Bezeichnung}``). Die übrigen
    Konten der Person bleiben im Dienst und werden mit dem Ergebnis verworfen."""
    s = dienst.stand(zugang.kennung)
    angeboten = {k["id"]: k for k in s.get("ergebnis", {}).get("konten", [])}
    if not angeboten:
        raise BankFehler("Die Kontenliste liegt nicht mehr vor; bitte noch einmal holen.")
    if not gewaehlt or not set(gewaehlt) <= set(angeboten):
        raise BankFehler("Bitte mindestens ein Konto wählen.")
    for konto in zugang.konten.exclude(aq_id__in=gewaehlt):
        konto.delete()  # die Umsätze bleiben (ohne Verweis); der Zugang ist persönlich
    for aq_id, bezeichnung in gewaehlt.items():
        k = angeboten[aq_id]
        Bankkonto.objects.update_or_create(
            zugang=zugang, aq_id=aq_id,
            defaults={"iban": k.get("iban", "")[:34], "nummer": k.get("nummer", "")[:34],
                      "bezeichnung": bezeichnung.strip()[:80]},
        )  # fmt: skip
    zugang.stand, zugang.freigabe_noetig = Bankzugang.Stand.FERTIG, False
    zugang.save(update_fields=["stand", "freigabe_noetig", "geaendert_am"])
    dienst.auftrag("fertig", zugang.kennung)


def loeschen(zugang: Bankzugang) -> None:
    """Entfernt den Zugang hier und seine Einstellungen im Dienst. Schon eingelesene Umsätze
    bleiben."""
    if dienst.verfuegbar():
        dienst.auftrag("abbrechen", zugang.kennung)
        dienst.auftrag("loeschen", zugang.kennung)
    zugang.delete()  # Geheimnis: endgültig, nicht in den Papierkorb


# --- Abrufen und einlesen -------------------------------------------------------------------


def laufender(zugang: Bankzugang) -> Abruf | None:
    return zugang.abrufe.filter(stand=Abruf.Stand.LAEUFT).first()


def _beenden(zugang: Bankzugang, stand: str, meldung: str = "", **werte) -> None:
    zugang.abrufe.filter(stand=Abruf.Stand.LAEUFT).update(
        stand=stand, meldung=meldung[:2000], beendet_am=timezone.now(), **werte
    )


def ab_wann(zugang: Bankzugang, heute: dt.date | None = None) -> dt.date:
    """Ab welchem Tag der nächste Abruf Umsätze holt: kurz vor dem letzten Abruf, beim ersten
    Mal so weit zurück wie eingestellt."""
    heute = heute or timezone.localdate()
    erster = heute - dt.timedelta(days=BankEinstellungen.laden().tage_zurueck)
    tage = [k.letzter_abruf - dt.timedelta(days=UEBERLAPPUNG) if k.letzter_abruf else erster
            for k in zugang.konten.all()]  # fmt: skip
    return min(tage, default=erster)


MAX_ZURUECK_TAGE = 3 * 366  # weiter zurück liefern Banken über FinTS in aller Regel nichts


def ab_pruefen(ab: dt.date, heute: dt.date | None = None) -> dt.date:
    """Von Hand gewählter Beginn des Abrufs: nicht in der Zukunft, höchstens drei Jahre zurück."""
    heute = heute or timezone.localdate()
    if ab > heute:
        raise BankFehler("Der Beginn des Abrufs liegt in der Zukunft.")
    if ab < heute - dt.timedelta(days=MAX_ZURUECK_TAGE):
        raise BankFehler("So weit zurück geht es nicht; höchstens drei Jahre.")
    return ab


def abrufen(zugang: Bankzugang, wer: str, pin: str = "", allein: bool = False,
            ab: dt.date | None = None) -> Abruf:  # fmt: skip
    """Startet den Abruf der gewählten Konten. ``ab``: Beginn von Hand (sonst kurz vor dem
    letzten Abruf); schon vorhandene Umsätze werden beim Einlesen nicht doppelt angelegt."""
    if not zugang.eingerichtet:
        raise BankFehler("Der Zugang ist noch nicht fertig eingerichtet.")
    konten = list(zugang.konten.values_list("aq_id", flat=True))
    if not konten:
        raise BankFehler("Für diesen Zugang ist kein Konto gewählt.")
    ab = ab_pruefen(ab) if ab else ab_wann(zugang)
    if zugang.paypal:
        mehr = {"paypal": True} | _paypal_angaben(zugang)
    else:
        mehr = {"pin": pin_von(zugang, pin)}
    dienst.auftrag("abrufen", zugang.kennung, konten=konten, ab=f"{ab:%Y%m%d}", allein=allein,
                   **mehr)  # fmt: skip
    _beenden(zugang, Abruf.Stand.ABGEBROCHEN)  # Reste eines Abrufs, den der Dienst nicht mehr kennt
    return Abruf.objects.create(zugang=zugang, zugang_name=zugang.name, wer=wer, allein=allein,
                                ab=ab)  # fmt: skip


def betrag_lesen(text: str) -> Decimal | None:
    """Liest einen Betrag, wie AqBanking ihn ausgibt („50.00“, „-12.50“, auch „1.234,56 EUR“)."""
    wert = text.strip().split(" ")[0].split(":")[0]
    if "," in wert:  # deutsche Schreibweise
        wert = wert.replace(".", "").replace(",", ".")
    try:
        return Decimal(wert).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def datum_lesen(text: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(text.strip(), "%d.%m.%Y").date()  # noqa: DTZ007 – nur das Datum
    except ValueError:
        return None


def schluessel(konto: Bankkonto, datum, betrag, name, iban, zweck, nummer: int) -> str:
    """Prüfsumme gegen doppeltes Einlesen. Die laufende Nummer unterscheidet gleiche Buchungen
    desselben Tages (z. B. zwei gleiche Daueraufträge)."""
    teile = [konto.iban or konto.nummer or konto.aq_id, f"{datum:%Y-%m-%d}", str(betrag),
             name.strip(), iban.strip(), " ".join(zweck.split()), str(nummer)]  # fmt: skip
    return hashlib.sha256("\x1f".join(teile).encode()).hexdigest()


VORGEMERKT_TAGE = 7  # so weit liegen Vormerkung und Buchung höchstens auseinander


def _gleich(text: str) -> str:
    """Zum Vergleichen: ohne Unterschiede in Leerzeichen, Zeilenwechseln und Großschreibung."""
    return " ".join((text or "").split()).lower()


def _vorgemerkte_entfernen(konto: Bankkonto, gelesen: set[str], kerne: list[tuple],
                           ab: dt.date | None = None) -> int:  # fmt: skip
    """Räumt Umsätze weg, die früher als „vorgemerkt“ mit abgeholt wurden und inzwischen mit
    anderem Datum gebucht sind: Die Bank nennt sie im abgeholten Zeitraum nicht mehr, wohl aber
    dieselbe Buchung (Betrag, Name, IBAN, Verwendungszweck) höchstens ``VORGEMERKT_TAGE`` entfernt.
    Nur Unberührtes – nichts, was eine Spende ist, aufgeteilt oder von jemandem bearbeitet wurde –
    und in den Papierkorb. ``ab``: Beginn des Abrufs (der abgeholte Zeitraum reicht mindestens so
    weit zurück, auch wenn die Bank für die ersten Tage nichts nennt). Verglichen wird ohne
    Unterschiede in Leerzeichen und Großschreibung – die Bank schreibt Vormerkung und Buchung nicht
    immer zeichengleich. Auch Umsätze, deren Konto nach einem neuen Einrichten nicht mehr verknüpft
    ist (gleicher Kontoname), zählen dazu."""
    if not kerne:
        return 0
    beginn = min([k[0] for k in kerne] + ([ab] if ab else []))
    dieses = Q(konto=konto) | Q(konto__isnull=True, konto_name=str(konto)[:80])
    reste = (Umsatz.objects.filter(dieses, datum__gte=beginn, spende__isnull=True,
                                   teile__isnull=True, bearbeitet_von="", einlesung__isnull=True)
             .exclude(stand=Umsatz.Stand.SPENDE).exclude(schluessel__in=gelesen))  # fmt: skip
    weg = [
        u for u in reste
        if any(b == u.betrag and _gleich(n[:200]) == _gleich(u.name)
               and _gleich(i[:34]) == _gleich(u.iban) and _gleich(z) == _gleich(u.zweck)
               and 0 < abs((d - u.datum).days) <= VORGEMERKT_TAGE for d, b, n, i, z in kerne)
    ]  # fmt: skip
    if weg:
        from apps.core import papierkorb

        papierkorb.loeschen(
            None, "Kontoumsatz", f"{len(weg)} vorgemerkte Umsätze, inzwischen gebucht", *weg,
            recht="bank.umsaetze", still=True, von="automatisch",
        )  # fmt: skip
    return len(weg)


def loeschbar(umsatz: Umsatz) -> bool:
    """Ob sich der Umsatz von Hand in den Papierkorb legen lässt (siehe ``loeschen_umsatz()``)."""
    return not (umsatz.spende_id or umsatz.teile.exists() or umsatz.personalposten.exists()
                or umsatz.kategorieteile.filter(ist_spende=True).exists())  # fmt: skip


def loeschen_umsatz(umsatz: Umsatz, benutzer) -> None:
    """Einen einzelnen Umsatz von Hand in den Papierkorb legen – z. B. eine Buchung, die doppelt
    in der Liste steht. Nicht, solange eine Spende, eine Aufteilung oder eine Zuordnung zu Personen
    daran hängt."""
    from apps.core import papierkorb

    if not loeschbar(umsatz):
        raise BankFehler("An diesem Umsatz hängt eine Spende oder eine Zuordnung. Bitte erst die "
                         "Zuordnung zurücknehmen.")  # fmt: skip
    betrag = f"{umsatz.betrag:.2f} €".replace(".", ",")
    papierkorb.loeschen(
        benutzer, "Kontoumsatz",
        f"Kontoumsatz vom {umsatz.datum:%d.%m.%Y}, {betrag}, {umsatz.name or umsatz.zweck[:60]}",
        umsatz, recht="bank.umsaetze",
    )  # fmt: skip


def _email(wert) -> str:
    """Die E-Mail-Adresse, die der Dienst zu einer Zahlung mitliefert – nur, wenn sie wie eine
    aussieht."""
    from apps.bank.spenden import email_im_text

    text = str(wert or "").strip()[:254].lower()
    return text if email_im_text(text) == text else ""


def _paypal_nummer(zweck: str) -> str:
    """Die Nummer einer PayPal-Zahlung am Ende des Verwendungszwecks (ADR 0207) – oder leer."""
    treffer = re.search(r"PayPal ([A-Z0-9]{10,})$", zweck or "")
    return treffer.group(1) if treffer else ""


def _gebuehren_je_zahlung(zeilen: list[dict]) -> dict[str, tuple]:
    """Gebühr je Nummer einer PayPal-Zahlung aus den Zeilen „Gebühr zu PayPal …“ (ADR 0209), als
    ``(datum, betrag, name, iban, zweck)`` wie beim Einlesen."""
    je: dict[str, tuple] = {}
    for z in zeilen:
        zweck = z.get("zweck", "")
        datum, betrag = datum_lesen(z.get("datum", "")), betrag_lesen(z.get("betrag", ""))
        if zweck.startswith("Gebühr zu PayPal ") and betrag and datum:
            je[_paypal_nummer(zweck)] = (datum, betrag, z.get("name", ""), z.get("iban", ""), zweck)
    return je


def _aus_datei_bestaetigen(konto: Bankkonto, kern: tuple, nummer: int, email: str,
                           gebuehr: Decimal = Decimal("0"),
                           gebuehr_kern: tuple | None = None) -> bool:  # fmt: skip
    """Liefert die Bank einen Umsatz, der schon aus einer Datei eingelesen ist, wird der
    eingelesene zum abgerufenen: Angaben der Bank, Kategorie und Entscheidungen bleiben."""
    from apps.bank import datei

    neu = schluessel(konto, *kern, nummer)
    if Umsatz.objects.filter(schluessel=neu).exists():
        return False
    datum, betrag, name, iban, zweck = kern
    alt = datei.von_der_bank(konto, datum, betrag, name, zweck, gebuehr)
    if alt is None:
        return False
    Umsatz.objects.filter(pk=alt.pk).update(
        schluessel=neu, datum=datum, betrag=betrag, name=name[:200], iban=iban[:34], zweck=zweck,
        email=alt.email or email, einlesung=None,
    )  # fmt: skip
    if gebuehr_kern is not None:
        # die eingelesene Gebühr wird zu der, die die Bank gleich mitliefert (statt doppelt)
        g_datum, g_betrag, g_name, g_iban, g_zweck = gebuehr_kern
        Umsatz.objects.filter(gebuehr_zu=alt, einlesung__isnull=False).update(
            schluessel=schluessel(konto, *gebuehr_kern, 1), datum=g_datum, betrag=g_betrag,
            name=g_name[:200], iban=g_iban[:34], zweck=g_zweck, einlesung=None,
        )  # fmt: skip
    return True


def einlesen(zugang: Bankzugang, ergebnis: dict, ab: dt.date | None = None) -> tuple[int, int]:
    """Legt die abgeholten Umsätze an; liefert ``(neu, schon vorhanden)``."""
    nur_eingaenge = BankEinstellungen.laden().nur_eingaenge
    neu = doppelt = 0
    heute = timezone.localdate()
    for konto in zugang.konten.all():
        zeilen = ergebnis.get("umsaetze", {}).get(konto.aq_id)
        if zeilen is None:
            continue
        gleiche: Counter = Counter()
        gelesen, kerne = set(), []
        aus_datei = konto.umsaetze.filter(einlesung__isnull=False).exists()
        gebuehren_je = _gebuehren_je_zahlung(zeilen) if aus_datei else {}
        for z in zeilen:
            datum, betrag = datum_lesen(z.get("datum", "")), betrag_lesen(z.get("betrag", ""))
            if datum is None or betrag is None or (nur_eingaenge and betrag <= 0):
                continue
            name, iban, zweck = z.get("name", ""), z.get("iban", ""), z.get("zweck", "")
            kern = (datum, betrag, name, iban, zweck)
            gleiche[kern] += 1
            kerne.append(kern)
            gelesen.add(schluessel(konto, *kern, gleiche[kern]))
            email = _email(z.get("email"))
            art = str(z.get("art") or "")[:20]
            angaben = z.get("angaben") if isinstance(z.get("angaben"), dict) else {}
            g_kern = gebuehren_je.get(_paypal_nummer(zweck)) if betrag > 0 else None
            gebuehr = g_kern[1] if g_kern else Decimal("0")
            if aus_datei and _aus_datei_bestaetigen(konto, kern, gleiche[kern], email, gebuehr,
                                                    g_kern):  # fmt: skip
                doppelt += 1  # früher aus einer Datei eingelesen, jetzt von der Bank (ADR 0264)
                continue
            eintrag, angelegt = Umsatz.objects.get_or_create(
                schluessel=schluessel(konto, *kern, gleiche[kern]),
                defaults={"konto": konto, "konto_name": str(konto)[:80], "datum": datum,
                          "betrag": betrag, "name": name[:200], "iban": iban[:34],
                          "zweck": zweck, "email": email, "buchungsart": art,
                          "angaben": angaben,
                          # Ausgänge sind nie Spenden: gleich erledigt („keine Spende“)
                          "stand": Umsatz.Stand.OFFEN if betrag > 0 else Umsatz.Stand.UEBERGANGEN},
            )  # fmt: skip
            if email and not angelegt and not eintrag.email:
                # schon früher abgeholt, als es die Angabe noch nicht gab: nachtragen
                Umsatz.objects.filter(pk=eintrag.pk).update(email=email)
            if art and not angelegt and not eintrag.buchungsart:
                Umsatz.objects.filter(pk=eintrag.pk).update(buchungsart=art)
            if angaben and not angelegt and not eintrag.angaben:
                Umsatz.objects.filter(pk=eintrag.pk).update(angaben=angaben)
            neu, doppelt = neu + angelegt, doppelt + (not angelegt)
        _vorgemerkte_entfernen(konto, gelesen, kerne, ab)
        konto.letzter_abruf = heute
        saldo = ergebnis.get("salden", {}).get(konto.aq_id) or {}
        stand, vom = betrag_lesen(saldo.get("betrag", "")), datum_lesen(saldo.get("datum", ""))
        if stand is not None:
            konto.saldo, konto.saldo_am = stand, vom or heute
        konto.save(update_fields=["letzter_abruf", "saldo", "saldo_am"])
        if zugang.paypal:
            from apps.bank import gebuehren

            gebuehren.zuordnen(konto)
    from apps.bank import ausgleich

    for konto in zugang.konten.all() if zugang.paypal else ():
        ausgleich.zuordnen(konto)
    ausgleich.bankseite()  # nach jedem Abruf: Bankkonto und PayPal kommen zu verschiedenen Zeiten
    from apps.bank import umbuchungen

    umbuchungen.erkennen()  # Geld von einem eigenen Konto: Umbuchung, samt Gegenbuchung
    umbuchungen.paaren()  # schon gekennzeichnete Hälften (z. B. PayPal) miteinander verknüpfen
    return neu, doppelt


def fortschreiben(zugang: Bankzugang) -> dict:
    """Gleicht den Zugang mit dem Stand des Dienstes ab und liefert diesen Stand: Schritte des
    Einrichtens rücken weiter, fertige Abrufe werden eingelesen, Fehler beenden den Abruf."""
    s = dienst.stand(zugang.kennung)
    stand, art = s["stand"], s.get("art", "")
    if stand == "fertig" and art == "paypal":
        _paypal_konto(zugang, s.get("ergebnis", {}))
        s = dienst.stand(zugang.kennung) | {"paypal_ok": True}
    elif stand == "fertig" and art == "einrichten" and zugang.stand == Bankzugang.Stand.NEU:
        zugang.stand = Bankzugang.Stand.VERFAHREN
        zugang.save(update_fields=["stand", "geaendert_am"])
    elif stand == "fertig" and art == "konten" and zugang.stand != Bankzugang.Stand.KONTEN:
        zugang.stand = Bankzugang.Stand.KONTEN
        zugang.save(update_fields=["stand", "geaendert_am"])
    elif stand == "fertig" and art == "abrufen":
        sperre = f"bank-einlesen-{zugang.pk}"
        if cache.add(sperre, 1, timeout=300):  # zwei Fenster lesen nicht gleichzeitig ein
            try:
                abruf = laufender(zugang)
                neu, doppelt = einlesen(zugang, s.get("ergebnis", {}),
                                        abruf.ab if abruf else None)  # fmt: skip
                dienst.auftrag("fertig", zugang.kennung)
                _beenden(zugang, Abruf.Stand.EINGELESEN, neu=neu, doppelt=doppelt)
                if neu:
                    from apps.bank import kategorien

                    # auch Ausgänge – die sind gleich erledigt, bekommen aber ihre Kategorie
                    ohne = Umsatz.objects.filter(konto__zugang=zugang, kategorie__isnull=True)
                    kategorien.lernen(ohne.exclude(stand=Umsatz.Stand.SPENDE))
                if neu and BankEinstellungen.laden().eindeutige_automatisch:
                    from apps.bank import spenden

                    spenden.eindeutige_uebernehmen(
                        Umsatz.objects.filter(stand=Umsatz.Stand.OFFEN, betrag__gt=0,
                                              konto__zugang=zugang).order_by("datum", "pk"),
                        spenden.AUTOMATISCH,
                    )  # fmt: skip
                if zugang.freigabe_noetig:
                    zugang.freigabe_noetig = False
                    zugang.save(update_fields=["freigabe_noetig"])
                s = dienst.stand(zugang.kennung)
            finally:
                cache.delete(sperre)
    elif art == "abrufen" and stand == "freigabe_noetig":
        _beenden(zugang, Abruf.Stand.FREIGABE, s.get("fehler") or "")
        if not zugang.freigabe_noetig:
            zugang.freigabe_noetig = True
            zugang.save(update_fields=["freigabe_noetig"])
            _freigabe_melden(zugang)
    elif art == "abrufen" and stand == "fehler":
        _beenden(zugang, Abruf.Stand.FEHLER, s.get("fehler") or "")
    elif stand == "frei":
        _beenden(zugang, Abruf.Stand.ABGEBROCHEN)
    return s


def freigegeben(zugang: Bankzugang) -> None:
    dienst.auftrag("freigegeben", zugang.kennung)


def abbrechen(zugang: Bankzugang) -> None:
    dienst.auftrag("abbrechen", zugang.kennung)


def verwerfen(zugang: Bankzugang) -> None:
    """Fehlermeldung schließen bzw. ein liegengebliebenes Ergebnis wegwerfen."""
    dienst.auftrag("fertig", zugang.kennung)
    _beenden(zugang, Abruf.Stand.ABGEBROCHEN)


# --- Automatischer Abruf --------------------------------------------------------------------


def _freigabe_melden(zugang: Bankzugang) -> None:
    from apps.core import benachrichtigung

    benachrichtigung.melden(
        "bank_freigabe", [zugang.benutzer.email],
        f"Kontoumsätze: Freigabe für „{zugang.name}“ nötig",
        f"Der automatische Abruf der Kontoumsätze für „{zugang.name}“ braucht eine neue Freigabe "
        "in Ihrer Banking-App. Bitte öffnen Sie in bintafeln „Mein Konto“, starten Sie dort den "
        "Abruf für diesen Bankzugang und geben Sie ihn in der App frei. Bis dahin ruft bintafeln "
        "diesen Zugang nicht mehr automatisch ab.",
        schluessel=f"bank-{zugang.pk}",
    )  # fmt: skip


def faellige(jetzt: dt.datetime | None = None) -> list[Bankzugang]:
    """Zugänge, die heute noch automatisch abzurufen sind."""
    jetzt = timezone.localtime(jetzt)
    if jetzt.hour < BankEinstellungen.laden().nachts_um:
        return []
    return list(
        Bankzugang.objects.filter(naechtlich=True, stand=Bankzugang.Stand.FERTIG,
                                  freigabe_noetig=False, benutzer__is_active=True)
        .exclude(pin_verschluesselt="").exclude(nachts_am=jetzt.date())
    )  # fmt: skip


def nachts(warten=time.sleep) -> int:
    """Ruft die fälligen Zugänge ab, ohne dass jemand dabei ist; liefert die Zahl der Abrufe.
    Verlangt die Bank eine Freigabe, wird die Person benachrichtigt und der Zugang ausgesetzt."""
    if not dienst.verfuegbar():
        return 0
    anzahl = 0
    for zugang in faellige():
        zugang.nachts_am = timezone.localdate()
        zugang.save(update_fields=["nachts_am"])  # auch nach einem Fehler heute nicht noch einmal
        try:
            if dienst.stand(zugang.kennung)["stand"] in dienst.AKTIV:
                continue  # die Person ruft gerade selbst ab
            abrufen(zugang, "automatisch", allein=True)
            ende = time.monotonic() + NACHTS_WARTEN
            while fortschreiben(zugang)["stand"] in dienst.AKTIV and time.monotonic() < ende:
                warten(2)
        except BankFehler as fehler:
            _beenden(zugang, Abruf.Stand.FEHLER, str(fehler))
        anzahl += 1
    return anzahl


# --- Liste der Umsätze ----------------------------------------------------------------------


ZULETZT_ANZAHLEN = (20, 50, 100)


def zuletzt_entschieden(anzahl: int = ZULETZT_ANZAHLEN[0]):
    """Die zuletzt entschiedenen Eingänge – „keine Spende“ oder als Spende übernommen –, neueste
    zuerst, zum Nachsehen und Zurücknehmen. Nur was sich wieder öffnen lässt: „keine Spende“ ohne
    Kategorie (keine Buchung von Hand, keine Umbuchung oder erkannte Gegenbuchung) und Eingänge mit
    genau einer zugeordneten Spende (keine aufgeteilte Sammellastschrift)."""
    keine = Q(
        stand=Umsatz.Stand.UEBERGANGEN, kategorie__isnull=True, von_hand=False, umbuchung=False
    )
    spende = Q(stand=Umsatz.Stand.SPENDE, spende__isnull=False)
    return (Umsatz.objects.filter(keine | spende, betrag__gt=0, bearbeitet_am__isnull=False)
            .select_related("spende__adresse")
            .order_by("-bearbeitet_am", "-pk")[:anzahl])  # fmt: skip


def bearbeiten(umsatz: Umsatz, stand: str, wer: str) -> None:
    """Setzt einen Umsatz auf „übergangen“ oder wieder auf „offen“."""
    # „Als Spende übernommen“ ändert sich nur, wenn die Spende inzwischen gelöscht wurde
    uebernommen = umsatz.stand == Umsatz.Stand.SPENDE and (
        umsatz.spende_id or umsatz.teile.exists()
    )
    if uebernommen or stand not in (Umsatz.Stand.OFFEN, Umsatz.Stand.UEBERGANGEN):
        raise BankFehler("Dieser Umsatz lässt sich so nicht ändern.")
    umsatz.stand, umsatz.bearbeitet_von, umsatz.bearbeitet_am = stand, wer[:150], timezone.now()
    if umsatz.ausgleich:
        # von bintafeln als Gegenbuchung einer eigenen Zahlung erkannt – von Hand zurückgenommen;
        # „Nein“ bleibt stehen, damit der nächste Abruf es nicht wieder erkennt
        umsatz.ausgleich = umsatz.umbuchung = False
        umsatz.ausgleich_zu = None  # steht wieder als eigene Zeile in der Liste
        if umsatz.gegenbuchung_id:
            from apps.bank import umbuchungen

            umbuchungen._loesen(umsatz)  # die andere Hälfte steht dann allein
    umsatz.save(
        update_fields=[
            "stand",
            "bearbeitet_von",
            "bearbeitet_am",
            "ausgleich",
            "umbuchung",
            "ausgleich_zu",
        ]
    )
