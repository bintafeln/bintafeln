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


# --- Lastschriftlauf (Schritt 2) -----------------------------------------------------------------

VORLAUF_TAGE = 2  # so viele Tage vor der Fälligkeit muss die Lastschrift bei der Bank sein


def faellig_vorschlag(heute=None):
    """Der nächste Monatserste, der noch mindestens ``VORLAUF_TAGE`` entfernt ist."""
    import datetime as dt

    from django.utils import timezone

    heute = heute or timezone.localdate()
    tag = heute + dt.timedelta(days=VORLAUF_TAGE)
    if tag.day != 1:
        tag = (tag.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return tag


def faellig_pruefen(faellig) -> None:
    """Fällig frühestens morgen: Für heute oder einen vergangenen Tag nimmt die Bank keine
    Lastschrift an – das Banking-Programm verwirft sie dann schon vor dem Senden."""
    from django.utils import timezone

    from apps.bank.dienst import BankFehler

    if faellig <= timezone.localdate():
        raise BankFehler(f"Fällig am {faellig:%d.%m.%Y} ist zu früh: Die Bank braucht Vorlauf. "
                         "Bitte einen späteren Fälligkeitstag wählen (in der Regel mindestens zwei "
                         "Tage).")  # fmt: skip


def mandat_gueltig(bank, am) -> bool:
    """Lässt sich von dieser Bankverbindung zum Tag ``am`` einziehen?"""
    from apps.adressen.models import iban_gueltig

    return bool(
        bank.iban and iban_gueltig(bank.iban) and bank.mandat_erteilt_am
        and bank.mandat_erteilt_am <= am
        and (bank.mandat_gueltig_bis is None or bank.mandat_gueltig_bis >= am)
    )  # fmt: skip


def _abos_weiter(lauf) -> None:
    """Nach dem Einreichen: Bei jedem Posten, der das Spenden-Abo der Adresse war (gleicher
    Betrag), rückt „Nächster Einzug am“ um einen Abstand weiter."""
    from apps.adressen.models import Bankverbindung

    for posten in lauf.posten.exclude(adresse=None):
        bank = Bankverbindung.objects.filter(adresse_id=posten.adresse_id).first()
        if bank and bank.abo and bank.abo_betrag_am(lauf.faellig_am) == posten.betrag:
            bank.einzug_weiter(lauf.faellig_am)


def kandidaten(faellig) -> list[dict]:
    """Alle Adressen mit gültigem Mandat zum Fälligkeitstag – vorbelegt mit dem Betrag ihres
    Spenden-Abos. ``abo_faellig`` ist nur ein Hinweis (das Abo ist in diesem Monat fällig):
    Angehakt wird nichts von selbst – wer eingezogen wird, hakt die Person einzeln an."""
    from apps.adressen.models import ABO_MONATE, Bankverbindung

    zeilen = []
    for bank in (Bankverbindung.objects.select_related("adresse")
                 .exclude(iban="").filter(mandat_erteilt_am__isnull=False)):  # fmt: skip
        if not mandat_gueltig(bank, faellig):
            continue
        if bank.abo and bank.abo_beendet(faellig):
            continue  # Spenden-Abo gekündigt: nach der letzten Zahlung nichts mehr einziehen
        # fällig: der eingetragene nächste Einzug ist erreicht – ohne Eintrag nach dem Rhythmus
        if bank.abo and bank.abo_betrag and bank.abo_naechster_einzug:
            faellig_abo = bank.abo_naechster_einzug <= faellig
        else:
            faellig_abo = bool(bank.abo and bank.abo_betrag
                               and faellig.month in ABO_MONATE.get(bank.abo, ()))  # fmt: skip
        zeilen.append({
            "bank": bank, "adresse": bank.adresse, "abo_faellig": faellig_abo,
            "naechster": bank.naechster_einzug(faellig),
            "betrag": bank.abo_betrag_am(faellig) or None,
            "zweck": f"Spende {_monat(faellig)}",
        })  # fmt: skip
    return sorted(zeilen, key=lambda z: (not z["abo_faellig"], z["adresse"].name.lower()))


MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]  # fmt: skip


def _monat(tag) -> str:
    return f"{MONATE[tag.month - 1]} {tag.year}"


def _sepa_text(text: str, laenge: int) -> str:
    """Nur Zeichen, die SEPA erlaubt: Umlaute umschreiben, Rest weglassen."""
    import re

    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"),
                     ("Ü", "Ue"), ("ß", "ss"), ("&", "+"), ("–", "-"), ("—", "-"), ("„", "'"),
                     ("“", "'"), ("€", "EUR")):  # fmt: skip
        text = text.replace(alt, neu)
    return " ".join(re.sub(r"[^A-Za-z0-9+?/\-:().,' ]", " ", text).split())[:laenge]


def entwurf_anlegen(posten: list[dict], faellig, wer: str):
    """Legt einen Lastschriftlauf als Entwurf an. ``posten``: je Einzug {"bank", "betrag",
    "zweck"}. Fehlt einer Bankverbindung die Mandatsreferenz, bekommt sie jetzt eine."""
    from decimal import Decimal

    from django.db import transaction

    from apps.bank.dienst import BankFehler
    from apps.bank.models import BankEinstellungen, Lastschriftlauf, Lastschriftposten

    glaeubiger = BankEinstellungen.laden().glaeubiger_id
    if not glaeubiger_id_gueltig(glaeubiger):
        raise BankFehler("Bitte zuerst unter Finanzen → Einstellungen → Kontoumsätze die "
                         "Gläubiger-Identifikationsnummer der Tafel eintragen.")  # fmt: skip
    if not posten:
        raise BankFehler("Bitte mindestens einen Zahler anhaken.")
    faellig_pruefen(faellig)
    with transaction.atomic():
        lauf = Lastschriftlauf.objects.create(faellig_am=faellig, glaeubiger_id=glaeubiger,
                                              erstellt_von=wer[:150])  # fmt: skip
        for p in posten:
            bank, betrag = p["bank"], Decimal(p["betrag"])
            if betrag <= 0:
                raise BankFehler(f"Der Betrag für {bank.adresse.name} muss größer als 0 sein.")
            if not mandat_gueltig(bank, faellig):
                raise BankFehler(f"Für {bank.adresse.name} gibt es kein gültiges Mandat.")
            if bank.abo and bank.abo_beendet(faellig):
                raise BankFehler(f"Das Spenden-Abo von {bank.adresse.name} ist gekündigt (letzte "
                                 f"Zahlung am {bank.abo_letzte_zahlung:%d.%m.%Y}).")  # fmt: skip
            if not bank.mandatsreferenz:
                bank.mandatsreferenz = mandatsreferenz_vorschlag(bank.adresse)
                bank.geaendert_von = wer[:150]
                bank.save()
            Lastschriftposten.objects.create(
                lauf=lauf, adresse=bank.adresse, name=_sepa_text(bank.adresse.name, 70),
                iban=bank.iban, mandatsreferenz=bank.mandatsreferenz,
                mandat_datum=bank.mandat_erteilt_am, betrag=betrag,
                zweck=_sepa_text(p.get("zweck") or f"Spende {_monat(faellig)}", 140),
            )  # fmt: skip
    return lauf


def einreichen(lauf, zugang, konto, wer: str, pin: str = ""):
    """Schickt den Lauf über den Bank-Dienst an die Bank (eine Sammellastschrift). Freigabe in
    der Banking-App wie beim Abruf; das Ergebnis liest ``fortschreiben()`` ein."""
    from django.utils import timezone

    from apps.bank import ablauf, dienst
    from apps.bank.dienst import BankFehler
    from apps.bank.models import Lastschriftlauf

    if lauf.stand not in (Lastschriftlauf.Stand.ENTWURF, Lastschriftlauf.Stand.FEHLER):
        raise BankFehler("Dieser Lauf ist schon eingereicht.")
    if konto.zugang_id != zugang.pk:
        raise BankFehler("Das Konto gehört nicht zu diesem Bankzugang.")
    if lauf.faellig_am <= timezone.localdate():
        raise BankFehler(
            f"Dieser Lauf war am {lauf.faellig_am:%d.%m.%Y} fällig – das ist zu früh für die "
            "Bank. Bitte den Lauf in den Papierkorb legen und unter „Neue Lastschriften“ mit "
            "einem späteren Fälligkeitstag neu anlegen."
        )
    posten = [{
        "name": p.name, "iban": p.iban, "betrag": f"{p.betrag:.2f}",
        "mandat": p.mandatsreferenz, "mandat_datum": f"{p.mandat_datum:%Y%m%d}",
        "zweck": p.zweck, "folge": p.folge,
    } for p in lauf.posten.all()]  # fmt: skip
    dienst.auftrag("lastschriften", zugang.kennung, konto=konto.aq_id, posten=posten,
                   glaeubiger=lauf.glaeubiger_id, faellig=f"{lauf.faellig_am:%Y%m%d}",
                   name=_sepa_text(konto.bezeichnung or zugang.name, 70),
                   pin=ablauf.pin_von(zugang, pin))  # fmt: skip
    lauf.zugang, lauf.konto, lauf.konto_name = zugang, konto, str(konto)[:80]
    lauf.stand, lauf.meldung = Lastschriftlauf.Stand.LAEUFT, ""
    lauf.eingereicht_von, lauf.eingereicht_am = wer[:150], timezone.now()
    lauf.save()


def fortschreiben(lauf) -> dict:
    """Gleicht einen laufenden Lauf mit dem Bank-Dienst ab; liefert dessen Stand."""
    from apps.bank import dienst
    from apps.bank.models import Lastschriftlauf

    if lauf.stand != Lastschriftlauf.Stand.LAEUFT or lauf.zugang is None:
        return {}
    s = dienst.stand(lauf.zugang.kennung)
    if s.get("art") != "lastschriften":
        return s
    if s["stand"] == "fertig":
        # eingereicht – aber nur bestätigt, wenn die Bank den Auftrag angenommen hat (ADR 0199)
        ergebnis = s.get("ergebnis") or {}
        hinweis = "" if ergebnis.get("bestaetigt", True) else (ergebnis.get("hinweis") or "")
        lauf.stand, lauf.meldung = Lastschriftlauf.Stand.EINGEREICHT, hinweis[:2000]
        dienst.auftrag("fertig", lauf.zugang.kennung)
        _abos_weiter(lauf)
    elif s["stand"] in ("fehler", "freigabe_noetig"):
        lauf.stand = Lastschriftlauf.Stand.FEHLER
        lauf.meldung = (s.get("fehler") or "Fehlgeschlagen.")[:2000]
    elif s["stand"] == "frei":
        lauf.stand, lauf.meldung = Lastschriftlauf.Stand.FEHLER, "Abgebrochen."
    else:
        return s
    lauf.save(update_fields=["stand", "meldung"])
    return s
