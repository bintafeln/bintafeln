"""Einen Kontoumsatz als Spende übernehmen (ADR 0188). Nichts entsteht von selbst: Ein Mensch
wählt den Spender und bestätigt. Dieselbe Spende kann schon da sein – von Hand erfasst oder aus
einem anderen Programm eingelesen –, deshalb wird vorher nach ähnlichen Spenden gesucht; statt
eine zweite anzulegen, lässt sich der Umsatz der vorhandenen zuordnen."""

import datetime as dt
import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import BooleanField, Case, Count, Exists, OuterRef, Q, Value, When
from django.db.models.functions import Concat, Lower, Replace
from django.utils import timezone

from apps.adressen.models import Adresse, iban_normal
from apps.bank.dienst import BankFehler
from apps.bank.models import Umsatz
from apps.spenden.models import Spende

TAGE = 7  # so weit darf das Datum einer vorhandenen Spende vom Umsatz abweichen
ZAHLUNGSWEG = "Überweisung"
# Woran man eine Organisation erkennt; alles andere gilt als Person
ORGANISATION = re.compile(
    r"&|\b(gmbh|mbh|ag|kg|ohg|ug|gbr|e\.\s?v\.?|ev|e\.\s?k\.?|stiftung|verein|firma|gemeinde|"
    r"kirche|kirchengemeinde|pfarrei|schule|apotheke|praxis|bank|sparkasse|club|genossenschaft)\b",
    re.IGNORECASE,
)


def _ohne_rechtsform(text: str) -> str:
    text = re.sub(r"[^a-z0-9äöüß]+", " ", (text or "").lower())
    return " ".join(
        re.sub(r"\b(e v|ev|ggmbh|gmbh|gemeinnuetzig|gemeinnützig)\b", " ", text).split()
    )


def eigene() -> tuple[set[str], set[str]]:
    """IBANs der eigenen Konten (alle Konten, die bintafeln abruft) und Namen der Tafel (aus den
    Tafel-Einstellungen und der Körperschaft für Zuwendungsbestätigungen)."""
    from apps.bank.models import Bankkonto
    from apps.core.models import TafelEinstellungen
    from apps.spenden.models import SpendenEinstellungen

    ibans = {iban_normal(i) for i in Bankkonto.objects.values_list("iban", flat=True) if i}
    namen = {
        _ohne_rechtsform(n)
        for n in (TafelEinstellungen.laden().name, SpendenEinstellungen.laden().koerperschaft)
        if n
    }
    return ibans, namen - {""}


def umbuchung(umsatz: Umsatz, eigen: tuple[set[str], set[str]] | None = None) -> bool:
    """Ein Eingang von einem eigenen Konto der Tafel (gleiche IBAN wie ein abgerufenes Konto) oder
    mit dem Namen der Tafel als Auftraggeber – eine Umbuchung, nie eine Spende."""
    if umsatz.umbuchung:  # von Hand so gekennzeichnet (z. B. Einzahlung der Barkasse)
        return True
    ibans, namen = eigen or eigene()
    return bool(
        (umsatz.iban and iban_normal(umsatz.iban) in ibans)
        or (umsatz.name and _ohne_rechtsform(umsatz.name) in namen)
    )


def moeglich(umsatz: Umsatz) -> bool:
    """Nur ein Eingang, der noch nicht als Spende übernommen ist – auch nicht zum Teil (ein
    aufgeteilter Umsatz mit Spendenteil, ADR 0247)."""
    if umsatz.stand == Umsatz.Stand.SPENDE and (umsatz.spende_id or umsatz.teile.exists()):
        return False
    return umsatz.betrag > 0 and not umsatz.kategorieteile.filter(ist_spende=True).exists()


def _pruefen(umsatz: Umsatz) -> None:
    if not moeglich(umsatz):
        raise BankFehler("Dieser Umsatz lässt sich nicht als Spende übernehmen.")


# Wörter, die Banken vor oder zwischen Namen setzen; sie stehen im Adressbuch meist nicht im Namen
FUELLWOERTER = {"und", "eheleute", "familie", "fam", "herr", "herrn", "frau", "prof", "dipl"}


# Banken schreiben ohne ß und Umlaute: „Floßdorf“ kommt als „FLOSSDORF“, „Müller“ als „MUELLER“ –
# oder nur als „MULLER“. Verglichen wird deshalb immer in der einfachsten Schreibweise, in der
# ü, ue und u dasselbe sind (ebenso ä/ae/a und ö/oe/o); die Reihenfolge der Ersetzungen zählt.
_ERSATZ = (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss"), ("ae", "a"), ("oe", "o"), ("ue", "u"))


def schreibweise(text: str) -> str:
    """Kleinbuchstaben, ä/ae→a, ö/oe→o, ü/ue→u, ß→ss – so werden Namen verglichen („Müller“,
    „Mueller“ und „Muller“ sind gleich). Nur zum Vergleichen, nie zum Anzeigen."""
    text = (text or "").lower()
    for alt, neu in _ERSATZ:
        text = text.replace(alt, neu)
    return text


def _schreibweise_db(feld):
    """Dieselbe Schreibweise in der Datenbank (für Filter auf Namen)."""
    ausdruck = Lower(feld)
    for alt, neu in _ERSATZ:
        ausdruck = Replace(ausdruck, Value(alt), Value(neu))
    return ausdruck


def _mit_namen(adressen):
    """Namen in der Vergleichs-Schreibweise; Vor- und Nachname der zweiten Person an der Adresse
    (Ehepaar, Gemeinschaftskonto) zählen mit."""
    return adressen.annotate(
        n_org=_schreibweise_db("organisation"),
        n_vor=_schreibweise_db(Concat("vorname", Value(" "), "vorname2")),
        n_nach=_schreibweise_db("nachname"),
        n_nach2=_schreibweise_db("nachname2"),
    )


def _namen_woerter(text: str) -> list[str]:
    """Die Wörter, nach denen ``nach_namen()`` sucht: ab drei Buchstaben, ohne Füllwörter."""
    return [schreibweise(w) for w in re.split(r"[\s,;.&+]+", text or "")
            if len(w) >= 3 and w.lower() not in FUELLWOERTER][:6]  # fmt: skip


def _paar_woerter(text: str) -> list[str]:
    """Die Wörter, nach denen ``nach_paar()`` sucht."""
    return [schreibweise(w) for w in re.split(r"[\s,;.&+]+", text or "")
            if len(w) >= 3 and w.lower() != "und"][:8]  # fmt: skip


def nach_namen(text: str, grenze: int = 10, anfang: bool = False) -> list[Adresse]:
    """Adressen, in deren Namen alle Wörter von ``text`` vorkommen (ab drei Buchstaben; ß und ss,
    ä, ae und a usw. gelten als gleich).

    ``anfang`` (Vorschläge beim Tippen): Sobald ein Wort drei Buchstaben hat, zählen auch kürzere –
    als Anfang eines Namens („Klaus M“ findet Klaus Müller, auch wenn es viele Klaus gibt)."""
    alle = [w for w in re.split(r"[\s,;.&+]+", text or "") if w]
    woerter = _namen_woerter(text)
    if not woerter:
        return []
    adressen = _mit_namen(Adresse.objects.all())
    for wort in woerter:
        adressen = adressen.filter(Q(n_org__contains=wort) | Q(n_vor__contains=wort)
                                   | Q(n_nach__contains=wort)
                                   | Q(n_nach2__contains=wort))  # fmt: skip
    if anfang:
        for wort in [schreibweise(w) for w in alle if len(w) < 3][:4]:
            adressen = adressen.filter(
                Q(n_nach__startswith=wort) | Q(n_nach2__startswith=wort)
                | Q(n_vor__startswith=wort) | Q(n_vor__contains=" " + wort)
                | Q(n_org__startswith=wort) | Q(n_org__contains=" " + wort)
            )  # fmt: skip
        adressen = adressen.order_by("nachname", "vorname", "organisation", "pk")
    return list(adressen[:grenze])


def nach_paar(text: str, grenze: int = 10) -> list[Adresse]:
    """Für Gemeinschaftskonten: Der Umsatz nennt zwei Personen („Irena und Horst Mustermann“,
    „Horst Mustermann Irena Schmidt“), im Adressbuch steht nur eine davon – oder umgekehrt. Es
    genügt, wenn ein Wort der Nachname ist und ein anderes im Vornamen vorkommt."""
    woerter = _paar_woerter(text)
    if len(woerter) < 2:
        return []
    treffer = Q()
    for nachname in woerter:
        vornamen = Q()
        for wort in woerter:
            if wort != nachname:
                vornamen |= Q(n_vor__contains=wort)
        treffer |= (Q(n_nach=nachname) | Q(n_nach2=nachname)) & vornamen
    return list(_mit_namen(Adresse.objects.filter(art=Adresse.Art.PERSON)).filter(treffer)[:grenze])


def frueher_unter_namen(umsatz: Umsatz) -> set[int]:
    """Zahlungsdienst ohne IBAN (PayPal): die Adressen, denen frühere Eingänge unter genau diesem
    Namen zugeordnet wurden. So lernt bintafeln die Zahler auch dort, wo weder IBAN noch
    E-Mail-Adresse mitkommen – ist es immer dieselbe Adresse, steht fest, wer es ist."""
    name = (umsatz.name or "").strip()
    if umsatz.iban or len(name) < 3:
        return set()
    return set(
        Umsatz.objects.filter(iban="", name__iexact=name, spende__isnull=False)
        .exclude(pk=umsatz.pk).values_list("spende__adresse", flat=True)
    )  # fmt: skip


def vorschlaege(umsatz: Umsatz) -> list[Adresse]:
    """Wer es sein könnte, das Sicherste zuerst: wessen IBAN im Adressbuch steht, wem frühere
    Umsätze von derselben IBAN zugeordnet wurden, dann Adressen mit passendem Namen (bei einer PLZ
    im Verwendungszweck die mit dieser PLZ vorn). Jede Adresse trägt ``grund`` (warum sie
    vorgeschlagen wird) und ``spenden_bisher``."""
    gefunden: dict[int, Adresse] = {}

    def dazu(adresse, grund):
        if adresse.pk not in gefunden:
            adresse.grund = grund
            gefunden[adresse.pk] = adresse

    iban = iban_normal(umsatz.iban)
    if iban:
        for a in Adresse.objects.filter(bank__iban=iban)[:10]:
            dazu(a, "gleiche IBAN im Adressbuch")
        fruehere = (Umsatz.objects.filter(iban=umsatz.iban, spende__isnull=False)
                    .exclude(pk=umsatz.pk).select_related("spende__adresse")[:20])  # fmt: skip
        for u in fruehere:
            dazu(u.spende.adresse, "frühere Spende von diesem Konto")
    email = email_im_text(umsatz.email)
    if email and not iban:
        for a in Adresse.objects.filter(email__iexact=email)[:10]:
            dazu(a, "gleiche E-Mail-Adresse im Adressbuch")
        fruehere = (Umsatz.objects.filter(email__iexact=email, spende__isnull=False)
                    .exclude(pk=umsatz.pk).select_related("spende__adresse")[:20])  # fmt: skip
        for u in fruehere:
            dazu(u.spende.adresse, "frühere Spende mit dieser E-Mail-Adresse")
    for a in Adresse.objects.filter(pk__in=frueher_unter_namen(umsatz)):
        dazu(a, "frühere Spende unter diesem Namen")
    # Stand bisher genau eine Adresse fest (Konto, E-Mail-Adresse, frühere Zuordnung), ist sie
    # vorgewählt – auch wenn weiter unten noch Adressen stehen, auf die nur der Name passt
    if len(gefunden) == 1:
        next(iter(gefunden.values())).vorwahl = True
    plz = (anschrift_im_zweck(umsatz.zweck) or {}).get("plz")
    namen = nach_namen(umsatz.name)
    for a in sorted(namen, key=lambda a: a.plz != plz) if plz else namen:
        # „Horst Mustermann“ im Umsatz, „Irena und Horst Mustermann“ im Adressbuch: dieselben
        # Spender – die Bestätigung geht an die Adresse, wie sie im Adressbuch steht
        paar = len(a.name.split()) > len(umsatz.name.replace(",", " ").split())
        dazu(a, ("Name steht in dieser Adresse (mehrere Personen)" if paar else "gleicher Name")
             + (" und PLZ" if plz and a.plz == plz else ""))  # fmt: skip
    for a in nach_paar(umsatz.name):
        dazu(a, "eine der Personen aus dem Umsatz")
    zahl = dict(Spende.objects.filter(adresse__in=gefunden).values_list("adresse")
                .annotate(n=Count("pk")))  # fmt: skip
    for a in gefunden.values():
        a.spenden_bisher = zahl.get(a.pk, 0)
        anzeigen(a)
    return list(gefunden.values())


TITEL = re.compile(
    r"\b((?:Prof\.?\s*)?Dr\.?(?:\s*(?:med|rer\.?\s*nat|phil|jur|h\.?\s*c)\.?)*|Prof\.?)\s",
    re.IGNORECASE,
)


def titel_laut_bank(name: str) -> str:
    """Ein akademischer Titel im Namen laut Bank („Dr. Paul …“ → „Dr.“), sonst ""."""
    treffer = TITEL.search((name or "") + " ")
    return " ".join(treffer.group(1).split()) if treffer else ""


def anzeigen(adresse: Adresse) -> Adresse:
    """Für Vorschläge: Name mit Titel und die ganze Anschrift in einer Zeile."""
    if adresse.art == Adresse.Art.PERSON:
        teile = (adresse.titel, adresse.vorname, adresse.nachname)
        adresse.voller_name = " ".join(t for t in teile if t) or adresse.name
    else:
        adresse.voller_name = adresse.name
    ort = " ".join(t for t in (adresse.plz, adresse.ort) if t)
    adresse.anschrift = ", ".join(
        t for t in (adresse.zusatz, adresse.strasse, ort, adresse.land) if t
    )
    return adresse


# --- Vermutlich eine Spende? ------------------------------------------------------------------


def mit_vermutung(umsaetze):
    """Ergänzt ``vermutlich``: ein Eingang, bei dem „Spende“ im Verwendungszweck steht oder von
    dessen Konto schon einmal gespendet wurde (frühere Zuordnung oder IBAN eines Spenders im
    Adressbuch). Die IBAN allein genügt nicht – eine Gutschrift von jemandem, an den die Tafel
    schon überwiesen hat, ist noch keine Spende. Nur ein Hinweis; übernommen wird nie von selbst."""
    schon_von_dort = Umsatz.objects.filter(iban=OuterRef("iban"), spende__isnull=False).exclude(
        pk=OuterRef("pk")
    )
    spender = Adresse.objects.filter(bank__iban=OuterRef("iban"), spenden__isnull=False)
    # ohne IBAN (PayPal): dieselbe E-Mail-Adresse wie eine frühere Spende oder ein Spender
    mail_von_dort = Umsatz.objects.filter(
        email__iexact=OuterRef("email"), spende__isnull=False
    ).exclude(pk=OuterRef("pk"))
    mail_spender = Adresse.objects.filter(email__iexact=OuterRef("email"), spenden__isnull=False)
    eigene_ibans, _ = eigene()
    return umsaetze.annotate(
        schon_gespendet=Case(
            When(Q(iban__in=eigene_ibans) & ~Q(iban=""), then=Value(False)),
            When(Q(iban="") & ~Q(email=""), then=Exists(mail_von_dort) | Exists(mail_spender)),
            When(Q(iban=""), then=Value(False)),
            When(~Q(iban=""), then=Exists(schon_von_dort) | Exists(spender)),
            default=Value(False), output_field=BooleanField(),
        ),
        vermutlich=Case(
            When(Q(iban__in=eigene_ibans), then=Value(False)),
            When(Q(betrag__gt=0) & (Q(zweck__icontains="spende") | Q(schon_gespendet=True)),
                 then=Value(True)),
            default=Value(False), output_field=BooleanField(),
        ),
    )  # fmt: skip


# --- Anschrift im Verwendungszweck ------------------------------------------------------------

_BUCHSTABEN = r"A-Za-zÄÖÜäöüß"
_WORT = rf"[{_BUCHSTABEN}.\-]+"
PLZ_ORT = re.compile(rf"(?<!\d)(\d{{5}})\s+([{_BUCHSTABEN}]{_WORT}(?: {_WORT}){{0,3}})")
_ENDUNG = (r"(?:str\.?|straße|strasse|weg|platz|allee|gasse|ring|damm|ufer|hof|chaussee|pfad|"
           r"steig|wall|markt|berg|garten|feld|kamp|busch|höhe|hoehe|grund|tal)")  # fmt: skip
# ein oder zwei Wörter, das letzte endet wie eine Straße, dahinter die Hausnummer
STRASSE = re.compile(
    rf"((?:{_WORT} )?[{_BUCHSTABEN}.\-]*{_ENDUNG})\s*(\d{{1,4}}\s?[a-zA-Z]?)(?![a-zA-Z0-9])",
    re.IGNORECASE,
)
_KEIN_ORT = re.compile(
    r"\b(spende|spenden\w*|bescheinigung|quittung|danke|dank|bitte|iban|bic|vom|von|und)\b.*$",
    re.IGNORECASE,
)
_ALLEIN = re.compile(rf"^{_ENDUNG}$", re.IGNORECASE)


def _schoen(text: str) -> str:
    text = " ".join(text.split()).strip(" ,.;:-")
    return text.title() if text.isupper() else text


# Wörter, die zu einem Straßennamen gehören, wenn sie davor stehen („Erstes Musterfeld“, „Zum
# Mustertal“). „an“, „in“, „bei“ fehlen mit Absicht: „Quittung an Hauptstr. 5“.
_VORSATZ = re.compile(
    r"^(am|im|zum|zur|sankt|st\.?|"
    r"(erste|zweite|dritte|vierte|alte|neue|gro(ß|ss)e|kleine|lange|kurze|obere|untere|"
    r"hintere|vordere|mittlere|hohe|breite)[rsn]?)$",
    re.IGNORECASE,
)
_HAUSNUMMER = re.compile(r"\d{1,4}\s?[a-zA-Z]?$")


def _strasse_davor(text: str) -> str:
    """Die Straße mit Hausnummer aus dem Text vor der PLZ. Trennt der Spender mit Kommas, ist es
    der Abschnitt direkt davor; sonst das Wort mit Straßenendung samt Hausnummer – mit dem Wort
    davor, wenn es zum Namen gehört („Erstes …“, „Am …“, „Lange Straße“)."""
    abschnitte = [a.strip() for a in re.split(r"[,;]", text) if a.strip()]
    # nur wenn auch vor der PLZ ein Komma steht – sonst ist der letzte Abschnitt ein halber Satz
    getrennt = text.rstrip().endswith((",", ";"))
    if getrennt and len(abschnitte) > 1 and _HAUSNUMMER.search(abschnitte[-1]):
        letzter = abschnitte[-1]
        if len(letzter.split()) <= 5 and any(z.isalpha() for z in letzter):
            return _schoen(letzter)[:200]
    funde = list(STRASSE.finditer(text))
    if not funde:
        return ""
    name, nummer = funde[-1].group(1), funde[-1].group(2)
    woerter = name.split()
    if len(woerter) == 2 and not _ALLEIN.match(woerter[1]) and not _VORSATZ.match(woerter[0]):
        name = woerter[1]
    return _schoen(f"{name} {nummer}")[:200]


EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


def email_im_text(text: str) -> str:
    """Die erste E-Mail-Adresse in einem Text (klein geschrieben) oder „“."""
    treffer = EMAIL.search(text or "")
    return treffer.group(0).rstrip(".").lower() if treffer else ""


def email_vorschlag(umsatz) -> str:
    """E-Mail-Adresse für einen neuen Spender aus dem Umsatz: was der Zahlungsdienst mitliefert
    (PayPal), sonst eine Adresse im Verwendungszweck. Nur ein Vorschlag zum Prüfen."""
    return email_im_text(umsatz.email) or email_im_text(umsatz.zweck)


def anschrift_im_zweck(zweck: str) -> dict | None:
    """Sucht im Verwendungszweck eine Anschrift (Spender schreiben oft dazu, wohin die
    Bescheinigung soll). Liefert ``{"strasse", "plz", "ort"}`` oder None; ohne PLZ mit Ort gilt
    nichts als Anschrift. Nur ein Vorschlag zum Prüfen – Banken kürzen und schreiben groß."""
    text = " ".join((zweck or "").split())
    treffer = PLZ_ORT.search(text)
    if not treffer:
        return None
    ort = _schoen(_KEIN_ORT.sub("", treffer.group(2)))
    if len(ort) < 2 or not (ort[0].isupper() or text.isupper()):
        return None
    strasse = _strasse_davor(text[: treffer.start()]) or _strasse_davor(text)
    return {"strasse": strasse[:200], "plz": treffer.group(1), "ort": ort[:100]}


def _strasse_normal(text: str) -> str:
    text = re.sub(r"strasse|str\.", "str", schreibweise(text))
    return re.sub(r"[^a-z0-9]", "", text)


def anschrift_weicht_ab(adresse: Adresse, gefunden: dict | None) -> bool:
    """Ob die Anschrift aus dem Verwendungszweck etwas anderes sagt als das Adressbuch."""
    if not gefunden:
        return False
    if gefunden["plz"] != (adresse.plz or "").strip():
        return True
    if not gefunden["strasse"]:
        return False
    # „Musterfeld 3“ und „Erstes Musterfeld 3“ sind dieselbe Straße – nur unvollständig gelesen
    # oder im Adressbuch kürzer geschrieben; gefragt wird erst bei einer anderen Straße
    a, b = _strasse_normal(gefunden["strasse"]), _strasse_normal(adresse.strasse)
    return not (a == b or (b and (a.endswith(b) or b.endswith(a))))


def anschrift_setzen(adresse: Adresse, angaben: dict, wer: str) -> None:
    """Trägt die geprüfte Anschrift aus dem Verwendungszweck ins Adressbuch ein."""
    adresse.strasse = angaben.get("strasse", "").strip()[:200] or adresse.strasse
    adresse.plz = angaben.get("plz", "").strip()[:10] or adresse.plz
    adresse.ort = angaben.get("ort", "").strip()[:100] or adresse.ort
    adresse.geaendert_am, adresse.geaendert_von = timezone.now(), wer[:150]
    adresse.save()


def aehnliche(umsatz: Umsatz, adresse: Adresse, betrag: Decimal | None = None) -> list[Spende]:
    """Spenden dieses Spenders mit demselben Betrag um denselben Tag, die noch keinem Umsatz
    zugeordnet sind – vermutlich dieselbe Spende. Nie eine Spende ohne Geldfluss (Verzicht).
    ``betrag``: der Teil des Umsatzes, der Spende ist (sonst der ganze)."""
    spanne = dt.timedelta(days=TAGE)
    return list(Spende.objects.filter(
        adresse=adresse, art=Spende.Art.GELD,
        betrag=umsatz.betrag if betrag is None else betrag,
        datum__range=(umsatz.datum - spanne, umsatz.datum + spanne), kontoumsaetze__isnull=True,
        sammelteile__isnull=True, umsatzteile__isnull=True,
    ).exclude(Spende.ohne_geld_q()))  # fmt: skip


def namensteile(name: str) -> dict:
    """Vorbelegung für eine neue Adresse aus dem Namen im Umsatz. Banken schreiben Namen
    unterschiedlich, deshalb ist das nur ein Vorschlag zum Ändern. „MUSTERMANN, ERIKA“ (Nachname
    vor dem Komma) wird zu Erika Mustermann."""
    name = " ".join((name or "").split())
    if name.isupper():
        name = name.title()
    if ORGANISATION.search(name):
        return {"art": Adresse.Art.ORGANISATION, "organisation": name.replace(",", "")[:200]}
    if name.count(",") == 1:
        nach, vor = (t.strip() for t in name.split(","))
        if nach and vor:
            return {"art": Adresse.Art.PERSON, "vorname": vor[:100], "nachname": nach[:100]}
    name = " ".join(name.replace(",", " ").split())
    *vorn, nachname = name.split() or [""]
    return {"art": Adresse.Art.PERSON, "vorname": " ".join(vorn)[:100], "nachname": nachname[:100]}


def zweck_kurz(zweck: str) -> str:
    """Der Verwendungszweck für die Spende. Sie fasst 200 Zeichen; ein längerer endet mit „…“ –
    vollständig bleibt er am Umsatz stehen."""
    text = " ".join(zweck.split())
    return text if len(text) <= 200 else text[:199] + "…"


def email_eintragen(umsatz: Umsatz, adresse: Adresse, wer: str) -> bool:
    """Trägt die E-Mail-Adresse, die der Zahlungsdienst zur Zahlung mitliefert (PayPal), beim
    Spender ein – nur wenn dort noch keine steht. Eine vorhandene wird nie überschrieben, und eine
    Adresse aus dem Verwendungszweck bleibt ein Vorschlag (die schreibt irgendwer hinein). Die
    Einwilligung, per E-Mail angeschrieben zu werden, setzt das nicht."""
    email = email_im_text(umsatz.email)
    if not email or email != umsatz.email.strip().lower() or adresse.email:
        return False
    adresse.email = email
    adresse.geaendert_am, adresse.geaendert_von = timezone.now(), wer[:150]
    adresse.save()
    return True


def _abschliessen(umsatz: Umsatz, spende: Spende, wer: str, email: bool = True) -> None:
    umsatz.stand, umsatz.spende = Umsatz.Stand.SPENDE, spende
    umsatz.bearbeitet_von, umsatz.bearbeitet_am = wer[:150], timezone.now()
    # eine Spende hat keine Kategorie – sonst zählte sie bei der Kategorie und bei den Spenden
    umsatz.kategorie, umsatz.kategorie_gelernt = None, False
    umsatz.save(update_fields=["stand", "spende", "bearbeitet_von", "bearbeitet_am", "kategorie",
                               "kategorie_gelernt"])  # fmt: skip
    if email:
        email_eintragen(umsatz, spende.adresse, wer)


@transaction.atomic
def uebernehmen(umsatz: Umsatz, adresse: Adresse, wer: str, email: bool = True) -> Spende:
    """Legt aus dem Umsatz eine Geldspende an. ``email=False``: die E-Mail-Adresse des
    Zahlungsdienstes nicht eintragen (der Spender wurde eben von Hand angelegt – was dort im
    Feld E-Mail steht oder fehlt, gilt)."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    _pruefen(umsatz)
    spende = Spende.objects.create(
        art=Spende.Art.GELD, adresse=adresse, datum=umsatz.datum, betrag=umsatz.betrag,
        zahlungsweg=ZAHLUNGSWEG, zweck=zweck_kurz(umsatz.zweck),
        eingetragen_von=wer[:150],
    )  # fmt: skip
    _abschliessen(umsatz, spende, wer, email)
    return spende


@transaction.atomic
def zuordnen(umsatz: Umsatz, spende: Spende, wer: str) -> None:
    """Ordnet den Umsatz einer vorhandenen Spende zu, statt eine zweite anzulegen."""
    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    _pruefen(umsatz)
    if spende.art != Spende.Art.GELD or spende.betrag != umsatz.betrag:
        raise BankFehler("Die Spende passt nicht zu diesem Umsatz (Betrag).")
    if _vergeben(spende):
        raise BankFehler("Dieser Spende ist schon ein Umsatz zugeordnet.")
    _abschliessen(umsatz, spende, wer)


def _vergeben(spende: Spende) -> bool:
    return (spende.kontoumsaetze.exists() or spende.sammelteile.exists()
            or spende.umsatzteile.exists())  # fmt: skip


# --- Spende als Teil eines aufgeteilten Umsatzes (ADR 0247, Nachtrag) ---------------------------


def _teil_sperren(teil):
    from apps.bank.models import Kategorieteil

    teil = Kategorieteil.objects.select_for_update().select_related("umsatz").get(pk=teil.pk)
    if not teil.ist_spende or teil.spende_id:
        raise BankFehler("Zu diesem Teil ist schon ein Spender gewählt.")
    return teil


@transaction.atomic
def teil_uebernehmen(teil, adresse: Adresse, wer: str, email: bool = True) -> Spende:
    """Legt für einen Spendenteil die Geldspende an – über genau den Betrag des Teils, mit dem
    Datum des Umsatzes."""
    teil = _teil_sperren(teil)
    umsatz = teil.umsatz
    spende = Spende.objects.create(
        art=Spende.Art.GELD, adresse=adresse, datum=umsatz.datum, betrag=teil.betrag,
        zahlungsweg=ZAHLUNGSWEG, zweck=zweck_kurz(umsatz.zweck),
        eingetragen_von=wer[:150],
    )  # fmt: skip
    teil.spende, teil.spende_angelegt = spende, True
    teil.save(update_fields=["spende", "spende_angelegt"])
    if email:
        email_eintragen(umsatz, adresse, wer)
    return spende


@transaction.atomic
def teil_zuordnen(teil, spende: Spende, wer: str) -> None:
    """Ordnet den Spendenteil einer vorhandenen Spende zu, statt eine zweite anzulegen."""
    teil = _teil_sperren(teil)
    if spende.art != Spende.Art.GELD or spende.betrag != teil.betrag:
        raise BankFehler("Die Spende passt nicht zu diesem Teil (Betrag).")
    if _vergeben(spende):
        raise BankFehler("Dieser Spende ist schon ein Umsatz zugeordnet.")
    teil.spende, teil.spende_angelegt = spende, False
    teil.save(update_fields=["spende", "spende_angelegt"])


def loesbar(umsatz: Umsatz) -> bool:
    """Ob sich die Zuordnung zur Spende wieder lösen lässt."""
    return umsatz.stand == Umsatz.Stand.SPENDE and bool(umsatz.spende_id)


@transaction.atomic
def loesen(umsatz: Umsatz, benutzer, spende_loeschen: bool) -> Spende | None:
    """Nimmt eine Zuordnung zurück: Der Umsatz ist wieder offen. Mit ``spende_loeschen`` geht die
    Spende dazu in den Papierkorb (war gar keine Spende); sonst bleibt sie in der Spendenliste
    (falsch zugeordnet). Eine bestätigte Spende lässt sich nicht löschen – erst die
    Zuwendungsbestätigung stornieren."""
    from apps.core import papierkorb

    umsatz = Umsatz.objects.select_for_update().get(pk=umsatz.pk)
    if not loesbar(umsatz):
        raise BankFehler("Diesem Umsatz ist keine Spende zugeordnet.")
    spende = umsatz.spende
    if spende_loeschen and spende.bestaetigt:
        raise BankFehler(
            f"Für diese Spende gibt es die Zuwendungsbestätigung Nr. {spende.bestaetigung.nummer}. "
            "Bitte zuerst die Bestätigung stornieren."
        )
    umsatz.stand, umsatz.spende = Umsatz.Stand.OFFEN, None
    umsatz.bearbeitet_von = (benutzer.get_full_name() or benutzer.get_username())[:150]
    umsatz.bearbeitet_am = timezone.now()
    umsatz.save(update_fields=["stand", "spende", "bearbeitet_von", "bearbeitet_am"])
    if spende_loeschen:
        papierkorb.loeschen(benutzer, "Spende", f"{spende} ({spende.adresse})", spende,
                            recht="spenden.erfassen")  # fmt: skip
        return None
    return spende


# --- Eindeutige Spenden: gesammelt oder von selbst übernehmen (ADR 0194) -----------------------

AUTOMATISCH = "automatisch"


def nach_anschrift(umsatz: Umsatz, gefunden: dict | None) -> Adresse | None:
    """Die eine Adresse im Adressbuch, die an der Anschrift aus dem Verwendungszweck wohnt und
    deren Name im Umsatz vorkommt (Auftraggeber oder Verwendungszweck) – sonst None."""
    if not gefunden:
        return None
    text = schreibweise(f"{umsatz.name} {umsatz.zweck}")
    treffer = []
    for a in Adresse.objects.filter(plz=gefunden["plz"])[:200]:
        if gefunden["strasse"] and _strasse_normal(a.strasse) != _strasse_normal(
            gefunden["strasse"]
        ):
            continue
        name = schreibweise((a.nachname if a.art == Adresse.Art.PERSON else a.organisation).strip())
        if len(name) >= 3 and name in text:
            treffer.append(a)
    return treffer[0] if len(treffer) == 1 else None


@dataclass
class Pruefung:
    """Ergebnis von ``pruefen_eindeutig()``: der Spender, eine vorhandene gleiche Spende (dann wird
    zugeordnet statt neu angelegt) – oder der Grund, warum der Eingang nicht eindeutig ist."""

    adresse: Adresse | None = None
    vorhanden: Spende | None = None
    grund: str = ""


def _namen_liste(pks) -> str:
    namen = [a.name for a in Adresse.objects.filter(pk__in=pks)[:3]]
    return ", ".join(namen) + (" …" if len(pks) > 3 else "")


class Vorrat:
    """Für das Prüfen vieler Eingänge nacheinander (``eindeutige()``): was für alle gleich ist,
    nur einmal aus der Datenbank holen – die eigenen Konten und die Namen im Adressbuch. Das
    Ergebnis ist dasselbe wie ohne Vorrat, nur schneller."""

    def __init__(self):
        from apps.bank import lastschrift_eingang
        from apps.spenden.models import Spende

        self.eigen = eigene()
        self.laeufe = lastschrift_eingang.offene_laeufe()
        self._namen = None
        # IBAN → Adressen: aus dem Adressbuch (vergleichbar geschrieben) und aus früheren
        # Zuordnungen (IBAN so, wie die Bank sie liefert; je Umsatz, damit der geprüfte selbst
        # nicht zählt)
        self.iban_adressbuch = defaultdict(set)
        for iban, pk in (
            Adresse.objects.exclude(bank__iban="")
            .filter(bank__isnull=False)
            .values_list("bank__iban", "pk")
        ):
            self.iban_adressbuch[iban].add(pk)
        self.iban_frueher = defaultdict(list)
        for iban, upk, apk in Umsatz.objects.filter(spende__isnull=False).values_list(
            "iban", "pk", "spende__adresse"
        ):
            self.iban_frueher[iban].append((upk, apk))
        self.spender = set(Spende.objects.values_list("adresse_id", flat=True).distinct())
        self.uebergangen = set(
            Umsatz.objects.filter(stand=Umsatz.Stand.UEBERGANGEN).values_list("iban", flat=True)
        )

    def iban_adressen(self, umsatz: Umsatz, iban: str) -> set:
        """Wie die beiden Abfragen in ``pruefen_eindeutig()``."""
        return set(self.iban_adressbuch.get(iban, ())) | {
            apk for upk, apk in self.iban_frueher.get(umsatz.iban, ()) if upk != umsatz.pk
        }

    def namen(self) -> list:
        """Je Adresse die Namen in der Vergleichs-Schreibweise wie ``_mit_namen()``."""
        if self._namen is None:
            self._namen = [
                (a, schreibweise(a.organisation), schreibweise(f"{a.vorname} {a.vorname2}"),
                 schreibweise(a.nachname), schreibweise(a.nachname2))
                for a in Adresse.objects.order_by("pk")
            ]  # fmt: skip
        return self._namen

    def nach_namen(self, text: str, grenze: int) -> list[Adresse]:
        """Wie ``nach_namen()`` (ohne ``anfang``)."""
        woerter = _namen_woerter(text)
        if not woerter:
            return []
        treffer = [a for a, *felder in self.namen()
                   if all(any(w in f for f in felder) for w in woerter)]  # fmt: skip
        return treffer[:grenze]

    def nach_paar(self, text: str, grenze: int) -> list[Adresse]:
        """Wie ``nach_paar()``."""
        woerter = _paar_woerter(text)
        if len(woerter) < 2:
            return []
        treffer = []
        for a, _org, vor, nach, nach2 in self.namen():
            if a.art != Adresse.Art.PERSON:
                continue
            if any((nach == n or nach2 == n) and any(w in vor for w in woerter if w != n)
                   for n in woerter):  # fmt: skip
                treffer.append(a)
                if len(treffer) >= grenze:
                    break
        return treffer


def pruefen_eindeutig(umsatz: Umsatz, vorrat: Vorrat | None = None) -> Pruefung:
    """Ob an diesem Eingang nichts zu entscheiden ist – mit Spender oder mit Grund.

    Wer es ist, muss feststehen: Im Verwendungszweck steht eine Anschrift, an der genau eine
    Adresse mit passendem Namen wohnt (sie geht vor – dorthin soll die Bestätigung); oder die IBAN
    gehört zu genau einer Adresse (IBAN im Adressbuch, frühere Zuordnungen von diesem Konto –
    so lernt bintafeln die Zahler); oder der Name passt auf genau eine Adresse – mit „Spende“ im
    Verwendungszweck genügt das, sonst muss sie schon gespendet haben.
    Dass es eine Spende ist, muss feststehen: „Spende“ steht im Verwendungszweck (in jeder
    Schreibweise, auch „Spendenabo“, „monatliche Spende“), oder die Adresse hat schon gespendet.
    Die IBAN allein genügt nicht.
    Gibt es genau eine gleiche Spende (gleicher Spender und Betrag, Datum höchstens ``TAGE``
    entfernt, noch keinem Umsatz zugeordnet – etwa aus WISO MeinVerein eingelesen), wird ihr
    zugeordnet statt eine zweite angelegt.
    Nicht eindeutig sind: Sammellastschriften, die Sammelbuchung eingereichter Lastschriften
    (ADR 0199), eine andere Anschrift im Verwendungszweck ohne
    passende Adresse, mehrere gleiche Spenden, und ein Konto, dessen Eingänge schon einmal als
    „keine Spende“ übergangen wurden (außer „Spende“ steht ausdrücklich da)."""
    from apps.bank import lastschrift_eingang, sammel

    if umsatz.stand != Umsatz.Stand.OFFEN or umsatz.betrag <= 0:
        return Pruefung(grund="kein offener Eingang")
    if sammel.anzahl(umsatz) is not None:
        return Pruefung(grund="Sammellastschrift – bitte aufteilen")
    if lastschrift_eingang.passende(umsatz, vorrat.laeufe if vorrat else None):
        return Pruefung(grund="Passt zu eingereichten Lastschriften – bitte zuordnen")
    if umbuchung(umsatz, vorrat.eigen if vorrat else None):
        return Pruefung(grund="Umbuchung von einem eigenen Konto der Tafel – keine Spende")
    wort = "spende" in (umsatz.zweck or "").lower()
    iban = iban_normal(umsatz.iban)
    im_zweck = anschrift_im_zweck(umsatz.zweck)
    adresse, ueber_namen = nach_anschrift(umsatz, im_zweck), False
    if adresse is None and iban:
        if vorrat:
            adressen = vorrat.iban_adressen(umsatz, iban)
        else:
            adressen = set(Adresse.objects.filter(bank__iban=iban).values_list("pk", flat=True))
            adressen |= set(
                Umsatz.objects.filter(iban=umsatz.iban, spende__isnull=False)
                .exclude(pk=umsatz.pk).values_list("spende__adresse", flat=True)
            )  # fmt: skip
        if len(adressen) > 1:
            grund = ("Von diesem Konto haben mehrere Adressen gespendet oder es steht bei "
                     f"mehreren im Adressbuch: {_namen_liste(adressen)}")  # fmt: skip
            return Pruefung(grund=grund)
        adresse = Adresse.objects.get(pk=adressen.pop()) if adressen else None
    email = email_im_text(umsatz.email)
    if adresse is None and not iban and email:
        # Zahlungsdienst ohne IBAN (PayPal): Die E-Mail-Adresse der zahlenden Person sagt, wer es
        # ist – wie sonst die IBAN: im Adressbuch oder aus früheren Zuordnungen
        adressen = set(Adresse.objects.filter(email__iexact=email).values_list("pk", flat=True))
        adressen |= set(
            Umsatz.objects.filter(email__iexact=email, spende__isnull=False)
            .exclude(pk=umsatz.pk).values_list("spende__adresse", flat=True)
        )  # fmt: skip
        if len(adressen) > 1:
            return Pruefung(grund="Mit dieser E-Mail-Adresse haben mehrere Adressen gespendet "
                                  f"oder sie steht bei mehreren im Adressbuch: "
                                  f"{_namen_liste(adressen)}")  # fmt: skip
        adresse = Adresse.objects.get(pk=adressen.pop()) if adressen else None
    unter_namen = False
    if adresse is None and not iban:
        # weder IBAN noch E-Mail-Adresse helfen: frühere Zuordnungen unter genau diesem Namen
        adressen = frueher_unter_namen(umsatz)
        if len(adressen) > 1:
            return Pruefung(grund="Eingänge unter diesem Namen wurden schon mehreren Adressen "
                                  f"zugeordnet: {_namen_liste(adressen)}")  # fmt: skip
        if adressen:
            adresse, unter_namen = Adresse.objects.get(pk=adressen.pop()), True
    if adresse is None:
        if vorrat:
            namen = vorrat.nach_namen(umsatz.name, 2) or vorrat.nach_paar(umsatz.name, 2)
        else:
            namen = nach_namen(umsatz.name, 2) or nach_paar(umsatz.name, 2)
        if not namen:
            return Pruefung(grund="Kein passender Spender im Adressbuch – bitte auswählen "
                                  "oder neu anlegen")  # fmt: skip
        if len(namen) > 1:
            return Pruefung(grund="Der Name passt auf mehrere Adressen – bitte auswählen")
        adresse, ueber_namen = namen[0], True
    # „Spende“ im Verwendungszweck macht es zur Spende; dann genügt ein Name, der auf genau eine
    # Adresse passt. Ohne das Wort muss die Adresse schon gespendet haben.
    if not (wort or (adresse.pk in vorrat.spender if vorrat else adresse.spenden.exists())):
        if ueber_namen:
            grund = (f"Nur der Name passt ({adresse.name}), kein „Spende“ im Verwendungszweck und "
                     "noch nie gespendet – bitte bestätigen")  # fmt: skip
            return Pruefung(grund=grund)
        return Pruefung(grund="Weder „Spende“ im Verwendungszweck noch früher gespendet")
    if (
        not wort
        and iban
        and (
            umsatz.iban in vorrat.uebergangen
            if vorrat
            else Umsatz.objects.filter(iban=umsatz.iban, stand=Umsatz.Stand.UEBERGANGEN).exists()
        )
    ):
        return Pruefung(grund="Von diesem Konto wurde schon einmal „keine Spende“ gewählt")
    if (
        not wort
        and not iban
        and email
        and Umsatz.objects.filter(email__iexact=email, stand=Umsatz.Stand.UEBERGANGEN,
                                  umbuchung=False).exists()
    ):  # fmt: skip
        return Pruefung(grund="Bei dieser E-Mail-Adresse wurde schon einmal „keine Spende“ "
                              "gewählt")  # fmt: skip
    if (
        not wort
        and unter_namen
        and Umsatz.objects.filter(iban="", name__iexact=umsatz.name.strip(),
                                  stand=Umsatz.Stand.UEBERGANGEN, umbuchung=False).exists()
    ):  # fmt: skip
        return Pruefung(grund="Unter diesem Namen wurde schon einmal „keine Spende“ gewählt")
    if anschrift_weicht_ab(adresse, im_zweck):
        dort = anzeigen(adresse).anschrift or "dort ohne Anschrift"
        return Pruefung(grund=f"Die Anschrift im Verwendungszweck weicht vom Adressbuch ab "
                              f"({adresse.name}: {dort}) – bitte entscheiden")  # fmt: skip
    gleiche = aehnliche(umsatz, adresse)
    if len(gleiche) > 1:
        return Pruefung(grund=f"Es gibt schon {len(gleiche)} gleiche Spenden von {adresse.name} "
                              "um diesen Tag – bitte die richtige wählen")  # fmt: skip
    return Pruefung(adresse=adresse, vorhanden=gleiche[0] if gleiche else None)


def eindeutig(umsatz: Umsatz) -> Adresse | None:
    """Der Spender, wenn an diesem Eingang nichts zu entscheiden ist – sonst None."""
    return pruefen_eindeutig(umsatz).adresse


def eindeutige(grenze: int = 500) -> list[tuple[Umsatz, Adresse]]:
    """Alle offenen Eingänge, die sich ohne Entscheidung zuordnen lassen, mit ihrem Spender."""
    # nur Eingänge, bei denen es einen Anhaltspunkt gibt – das spart die Einzelprüfung der übrigen
    bekannt = (
        Q(zweck__icontains="spende")
        | Exists(Adresse.objects.filter(bank__iban=OuterRef("iban")).exclude(bank__iban=""))
        | Exists(
            Umsatz.objects.filter(iban=OuterRef("iban"), spende__isnull=False).exclude(iban="")
        )
        # Zahlungsdienst ohne IBAN (PayPal): Dort steht selten „Spende“ – jeder offene Eingang
        # wird geprüft, ob die Person (E-Mail-Adresse oder Name) schon gespendet hat
        | Q(iban="", konto__zugang__art="paypal")
    )
    offen = Umsatz.objects.filter(bekannt, stand=Umsatz.Stand.OFFEN, betrag__gt=0)
    paare, vorrat = [], Vorrat()
    # alle Kandidaten ansehen (nicht nur die ältesten), bis ``grenze`` gefunden sind
    for umsatz in offen.order_by("datum", "pk"):
        pruefung = pruefen_eindeutig(umsatz, vorrat)
        if pruefung.adresse is not None:
            umsatz.vorhanden = pruefung.vorhanden
            paare.append((umsatz, pruefung.adresse))
            if len(paare) >= grenze:
                break
    return paare


def eindeutige_uebernehmen(umsaetze, wer: str) -> int:
    """Übernimmt die genannten Umsätze als Spenden – jeden nur, wenn er in diesem Augenblick noch
    eindeutig ist. Gibt es die Spende schon (genau eine gleiche), wird ihr zugeordnet; zwei gleiche
    Eingänge desselben Spenders am selben Tag sind zwei Spenden. Liefert die Zahl der Umsätze."""
    anzahl = 0
    for umsatz in umsaetze:
        pruefung = pruefen_eindeutig(umsatz)
        if pruefung.adresse is None:
            continue
        try:
            if pruefung.vorhanden is not None:
                zuordnen(umsatz, pruefung.vorhanden, wer)
            else:
                uebernehmen(umsatz, pruefung.adresse, wer)
        except BankFehler:
            continue
        anzahl += 1
    return anzahl
