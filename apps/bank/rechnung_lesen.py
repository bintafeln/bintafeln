"""Rechnungen lesen und Buchungen dazu vorschlagen (ADR 0273, Nachtrag).

Aus einer hochgeladenen Rechnung liest bintafeln den Text – bei einem PDF mit Text direkt, sonst
über die Texterkennung auf dem Server (Tesseract) – und merkt sich nur, woran sich eine Buchung
erkennen lässt: Nummern (Rechnungs-, Bestell-, Kundennummer), Rechnungsbetrag, IBAN, Datum und
die Namen aus der Rechnung, die auch als Name einer Buchung vorkommen. Der Text selbst wird nicht
gespeichert. Daraus entsteht ein Vorschlag je Rechnung; zugeordnet wird erst,
wenn ein Mensch die Vorschau bestätigt. Nichts verlässt den Server.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import shutil
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.adressen.models import iban_normal
from apps.bank.models import Beleg, Umsatz
from apps.core import privatdateien

SEITEN = 3  # so viele Seiten einer Rechnung werden gelesen
DPI = 200  # Auflösung für die Texterkennung eingescannter PDFs
JE_AUFRUF = 8  # so viele Rechnungen liest ein Aufruf (Texterkennung dauert Sekunden je Seite)
NUMMERN_HOECHSTENS = 60
BETRAEGE_HOECHSTENS = 40
KANDIDATEN = 6  # so viele Buchungen stehen je Rechnung zur Wahl
# Stimmt nur der Betrag, muss die Buchung nah am Rechnungsdatum liegen (Vorkasse bis Zahlungsziel)
TAGE_VORHER, TAGE_NACHHER = 14, 45
STAND = 8  # Fassung der Merkmale; mit einer älteren gelesene Rechnungen werden neu gelesen
NAMEN_HOECHSTENS = 30
# Wörter, die in Dateinamen und Rechnungen stehen, aber niemanden bezeichnen
KEIN_NAME = {
    "rechnung", "rechnungen", "beleg", "belege", "quittung", "scan", "scanner", "kopie", "datei",
    "gutschein", "gutscheine", "invoice", "gmbh", "mbh", "und", "der", "die", "das", "von", "fuer",
    "tafel", "verein", "bank", "sparkasse", "volksbank", "konto", "kunde", "kunden", "datum",
    "herr", "frau", "firma", "nummer", "seite", "summe", "betrag", "euro", "deutschland",
    "strasse", "stadt", "zahlung", "lastschrift", "ueberweisung", "gutschrift", "paypal",
}  # fmt: skip

# Tausender nur mit Punkt: Ein Leerzeichen trennt in Rechnungen meist Spalten („19   419,33“ ist
# der Steuersatz 19 neben dem Preis 419,33, nicht 19.419,33).
BETRAG = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+)[,.](\d{2})(?!\d|[.,]\d)")
IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?)\b")
DATUM = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b")
WORT = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-_.]{3,29}")
# was vor einer Nummer steht, die im Verwendungszweck einer Überweisung wiederkehrt
MARKE = re.compile(
    r"((?<![a-zäöüß])(?:re\.?|r(?=-nr)|kd\.?|order)|rechnung|rechn\.?|beleg|bestell|auftrag|kunden"
    r"|vertrag|vorgang|invoice|referenz|aktenzeichen|kassenzeichen|mandat|versicherung)"
    r"([a-zäöü\-\s.]{0,14}?)(nr\.?|nummer|no\.?|number|#|:)"
    r"[\s:#.>]*([A-Za-z0-9][A-Za-z0-9/\-_. ]{2,29})",
    re.IGNORECASE,
)
# … aber nicht diese: Sie stehen auf jeder Rechnung desselben Absenders (Steuernummer,
# Handelsregister) oder bezeichnen etwas anderes (Artikel, Fahrgestell, Rufnummer)
KEINE_NUMMER = re.compile(
    r"(?<![a-zäöüß])(reg|steuer|ust|weee|eori|gl[äa]ubiger|fahrg|artikel|art\.|hrb|hra|konto|ruf"
    r"|tel|schl[üu]ssel|iban|bic|blz|pos\.|mwst|vat|uid|h[äa]ndler|makler|zahlschein|typ)",
    re.IGNORECASE,
)
# „Rechnung 4711“ ohne „Nr.“ – nur Ziffern, damit kein Wort zur Nummer wird
RECHNUNG_ZAHL = re.compile(r"(?<![a-zäöüß])(?:werkstatt)?rechnung[ \t]+(\d[\d\-/]{3,14})(?![\d.,])",
                           re.IGNORECASE)  # fmt: skip
# Umsatzsteuer-, WEEE- und EORI-Nummern („DE123456789“) und Steuernummern („112/5740/1234“)
KENNUNG = re.compile(r"DE\d{7,11}|\d{2,3}/\d{3,4}/\d{4,5}")
MONATE = {
    "januar": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "marz": 3, "mär": 3,
    "mrz": 3, "april": 4, "apr": 4, "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9, "oktober": 10, "okt": 10,
    "november": 11, "nov": 11, "dezember": 12, "dez": 12,
}  # fmt: skip
DATUM_WORT = re.compile(
    r"(?<!\d)(\d{1,2})\.?[ \t]+("
    + "|".join(sorted(MONATE, key=len, reverse=True))
    + r")\.?[ \t]+(\d{4})(?!\d)",
    re.IGNORECASE,
)
DATUM_ISO = re.compile(r"(?<![\d\-])(20\d\d)-(\d\d)-(\d\d)(?![\d\-])")
# ausdrücklich das Datum der Rechnung …
DATUM_MARKE = re.compile(
    r"(rechnungs?[\s\-.]{0,2}datum|belegdatum|rechnung vom|invoice date|ausstellungsdatum"
    r"|ausgestellt am|datum der rechnung)",
    re.IGNORECASE,
)
# … sonst ein allein stehendes „Datum“ oder „Ort, den 12.03.2026“
DATUM_SCHWACH = re.compile(r"((?<![a-zäöüß.\-])datum(?![a-zäöü])|,[ \t]*den\b)", re.IGNORECASE)
# Daten, die nicht das der Rechnung sind: Zeiträume, Fälligkeit, Abbuchung, Erstzulassung …
KEIN_RECHNUNGSDATUM = re.compile(
    r"(\bam|\bzum|\bbis|\bab|\bseit|\bvom|f[äa]llig\w*|g[üu]ltig\w*|abbuch\w*|einzug\w*|erstzul\w*"
    r"|geb\.|geboren|leistungs\w*|liefer\w*|valuta\w*|annahme\w*|zeitraum|zeitpunkt)[\s:.]*$",
    re.IGNORECASE,
)
# Wer die Rechnung geschrieben hat: der Name vor der Rechtsform
RECHTSFORM = re.compile(
    r"(?<![A-Za-zäöüÄÖÜß])(GmbH\s*[&+]\s*Co\.?\s*KG|gGmbH|GmbH|mbH|KGaA|AG|SE|KG|OHG"
    r"|UG|e\.\s?K\.|eG|Ltd\.?|S\.[àa]\s?r\.l\.|B\.V\.|Inc\.?)(?![A-Za-zäöüÄÖÜß])"
)
KEIN_HAENDLER = re.compile(r"(bank|sparkasse|kasse\b|versicherer im|amtsgericht|gesch[äa]ftsf)",
                           re.IGNORECASE)  # fmt: skip
GESAMT = re.compile(
    r"(gesamt|summe|endbetrag|rechnungsbetrag|zahlbetrag|zu zahlen|zu überweisen|bruttobetrag"
    r"|total|forderung|abbuch|eingezogen)",
    re.IGNORECASE,
)
# … aber nicht, was nur ein Teil davon ist
KEIN_GESAMT = re.compile(r"(netto|zwischensumme|mwst|ust\b|steuer|rabatt|skonto)", re.IGNORECASE)
# „Gesamtbetrag inkl. 19 % MwSt.“ ist der Betrag, der zu zahlen ist
MIT_STEUER = re.compile(r"(inkl|incl|einschl|brutto)", re.IGNORECASE)


def _alle_daten(inhalt: str) -> list[tuple[int, int, dt.date]]:
    """Alle Daten im Text mit ihrer Stelle (Anfang, Ende): 12.03.2026, 12. März 2026, 2026-03-12."""
    funde = []
    for t in DATUM.finditer(inhalt):
        funde.append((t.start(), t.end(), t.group(3), t.group(2), t.group(1)))
    for t in DATUM_WORT.finditer(inhalt):
        funde.append((t.start(), t.end(), t.group(3), MONATE[t.group(2).lower()], t.group(1)))
    for t in DATUM_ISO.finditer(inhalt):
        funde.append((t.start(), t.end(), t.group(1), t.group(2), t.group(3)))
    liste, spaetestens = [], timezone.localdate() + dt.timedelta(days=60)
    for anfang, ende, jahr, monat, tag in sorted(funde):
        try:
            datum = dt.date(int(jahr) + (2000 if len(str(jahr)) == 2 else 0), int(monat), int(tag))
        except ValueError:
            continue
        if dt.date(2000, 1, 1) <= datum <= spaetestens:
            liste.append((anfang, ende, datum))
    return liste


def _hinter(marke: re.Pattern, inhalt: str, daten: list) -> list[dt.date]:
    """Die Daten, die gleich hinter einer Marke stehen (ohne andere Ziffern dazwischen)."""
    liste = []
    for t in marke.finditer(inhalt):
        for anfang, _ende, datum in daten:
            if t.end() <= anfang <= t.end() + 28 and not re.search(r"\d", inhalt[t.end() : anfang]):
                liste.append(datum)
                break
    return liste


def rechnungsdatum(inhalt: str) -> dt.date | None:
    """Das Datum der Rechnung: das hinter „Rechnungsdatum“, sonst hinter „Datum“ oder „…, den“,
    sonst das früheste der Rechnung – ohne Zeiträume, Fälligkeit, Abbuchung und ohne Daten, die
    mehr als ein Jahr vor dem jüngsten liegen (etwa „Kunde seit“)."""
    daten = _alle_daten(inhalt)
    if not daten:
        return None
    for marke in (DATUM_MARKE, DATUM_SCHWACH):
        genannt = _hinter(marke, inhalt, daten)
        if genannt:
            return genannt[0]
    frei = []
    for anfang, ende, datum in daten:
        davor, danach = inhalt[max(0, anfang - 24) : anfang], inhalt[ende : ende + 8]
        zeitraum = re.match(r"\s*(-|–|bis)\s*\d", danach) or re.search(
            r"\d\.?\s*(-|–|bis)\s*$", davor
        )
        if not zeitraum and not KEIN_RECHNUNGSDATUM.search(davor):
            frei.append(datum)
    alle = [d for _a, _e, d in daten]
    juengstes = max(alle)
    neu = [d for d in (frei or alle) if d >= juengstes - dt.timedelta(days=365)]
    return min(neu or alle)


def haendler(inhalt: str, eigene: set[str] | None = None) -> str:
    """Wer die Rechnung geschrieben hat: der Name vor einer Rechtsform („Musterhandel GmbH“) –
    der häufigste, bei Gleichstand der erste. Leer, wenn keiner erkennbar ist."""
    eigene = eigene or set()
    funde: dict[str, list[int]] = {}
    zeilen = [z.strip() for z in inhalt.splitlines()]
    for nr, zeile in enumerate(zeilen):
        for t in RECHTSFORM.finditer(zeile):
            davor = re.split(r"[,;|·•:(]|\s{2,}| - ", zeile[: t.start()])[-1].strip(" .-")
            davor = re.sub(
                r"^.*\b(Verkauft von|Verkauft|von|durch|bei|an die|der|die)\s+", "", davor
            )
            woerter = [w for w in davor.split() if re.match(r"[A-ZÄÖÜ0-9&+]", w)][-4:]
            if not woerter and nr and len(zeilen[nr - 1]) <= 40:
                woerter = [w for w in zeilen[nr - 1].split() if re.match(r"[A-ZÄÖÜ0-9&]", w)][-4:]
            name = " ".join(woerter).strip(" .-&+")
            if (len(re.sub(r"[^A-Za-zäöüÄÖÜß]", "", name)) < 3 or KEIN_HAENDLER.search(zeile)
                    or _woerter(name) & eigene):  # fmt: skip
                continue
            form = re.sub(r"\s+", " ", t.group(1))
            funde.setdefault(f"{name} {form}", []).append(nr)
    if not funde:
        return ""
    return min(funde, key=lambda n: (-len(funde[n]), funde[n][0]))[:60]


def brutto(betraege: list[Decimal]) -> list[Decimal]:
    """Beträge, die sich als Brutto nachrechnen lassen: Es gibt den Nettobetrag dazu (19 % oder
    7 % weniger). So findet sich der Rechnungsbetrag auch in Tabellen ohne „Gesamt“ davor."""
    menge = set(betraege)
    gefunden = []
    for b in sorted(menge, reverse=True):
        for satz in (Decimal("1.19"), Decimal("1.07")):
            netto = (b / satz).quantize(Decimal("0.01"))
            if any(netto + d in menge for d in (Decimal("0"), Decimal("0.01"), Decimal("-0.01"))):
                gefunden.append(b)
                break
    return gefunden


NAMENSWORT = re.compile(r"[a-z0-9]{4,}")


def _woerter(text: str) -> set[str]:
    """Die Wörter eines Namens in der Schreibweise, in der Namen verglichen werden – ohne die, die
    niemanden bezeichnen („GmbH“, „Rechnung“) und ohne reine Zahlen."""
    from apps.bank.spenden import schreibweise

    return {w for w in NAMENSWORT.findall(schreibweise(text))
            if w not in KEIN_NAME and not w.isdigit()}  # fmt: skip


def _eigene_woerter() -> set[str]:
    """Der Name der Tafel steht auf jeder Rechnung – er sagt nichts über die Buchung."""
    from apps.core.models import TafelEinstellungen

    return _woerter(TafelEinstellungen.laden().name)


def namen_im_text(inhalt: str) -> list[str]:
    """Wörter der Rechnung, die auch im Namen einer Buchung vorkommen (wer bezahlt wurde oder
    gezahlt hat) – nur diese werden gemerkt, nicht der Text."""
    im_text = _woerter(inhalt) - _eigene_woerter()
    if not im_text:
        return []
    bekannt: set[str] = set()
    for name in Umsatz.objects.exclude(name="").values_list("name", flat=True).distinct():
        bekannt |= _woerter(name) & im_text
        if len(bekannt) == len(im_text):
            break
    return sorted(bekannt)[:NAMEN_HOECHSTENS]


def texterkennung_vorhanden() -> bool:
    return shutil.which("tesseract") is not None


def _ocr(bild) -> str:
    """Text eines Bildes (PIL) über Tesseract; in Tests ersetzen."""
    import pytesseract
    from PIL import ImageOps

    bild = ImageOps.exif_transpose(bild).convert("L")
    if max(bild.size) < 1600:  # kleine Fotos vergrößern hilft der Erkennung
        faktor = 1600 / max(bild.size)
        bild = bild.resize((round(bild.width * faktor), round(bild.height * faktor)))
    try:
        return pytesseract.image_to_string(bild, lang="deu+eng", config="--psm 6", timeout=40)
    except RuntimeError:  # Zeit überschritten
        return ""


def pdf_text(daten: bytes) -> str:
    """Der Text, der im PDF selbst steht (ohne Texterkennung) – geht schnell."""
    from pypdf import PdfReader

    seiten = PdfReader(io.BytesIO(daten)).pages[:SEITEN]
    return "\n".join((s.extract_text() or "") for s in seiten)


def text(daten: bytes, typ: str) -> str:
    """Der Text der ersten Seiten: aus dem PDF selbst, sonst über die Texterkennung. Leer, wenn
    sich nichts lesen lässt (oder die Texterkennung fehlt)."""
    from PIL import Image

    try:
        if typ != "application/pdf":
            return _ocr(Image.open(io.BytesIO(daten))) if texterkennung_vorhanden() else ""
        gelesen = pdf_text(daten)
        if len(gelesen.strip()) >= 20 or not texterkennung_vorhanden():
            return gelesen
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(daten)
        try:
            return "\n".join(
                _ocr(pdf[n].render(scale=DPI / 72).to_pil()) for n in range(min(len(pdf), SEITEN))
            )
        finally:
            pdf.close()
    except Exception:  # noqa: BLE001 – eine unlesbare Datei ist kein Fehler, nur kein Vorschlag
        return ""


# Diese Nummern stehen in jeder Zahlung an denselben Empfänger – sie sagen, an wen, nicht welche
DAUERNUMMER = ("kunden", "kd", "vertrag", "mandat", "versicherung")


def _kern(wert: str) -> str:
    """Nur Buchstaben und Ziffern, groß – so stehen Nummern im Verwendungszweck oft ohne Striche."""
    return re.sub(r"[^A-Z0-9]", "", wert.upper())


def _nur_nummer(wert: str) -> str:
    """Hinter der Nummer steht oft gleich das nächste Wort („RG262336 Rechnungsdatum“): Es zählen
    nur die Stücke mit Ziffern – und ein kurzes Kürzel davor („RE 2026 0815“)."""
    teile = wert.split()
    behalten: list[str] = []
    for nummer, teil in enumerate(teile):
        ziffer = any(c.isdigit() for c in teil)
        kuerzel = (not behalten and len(teil) <= 3 and nummer + 1 < len(teile)
                   and any(c.isdigit() for c in teile[nummer + 1]))  # fmt: skip
        if not (ziffer or kuerzel):
            break
        # „135378-Musterstr.“: hinter Strich, Punkt oder Schrägstrich hängt ein Wort, keine Nummer
        stuecke = [x for x in re.split(r"(?<=[/\-_.])", teil) if x]
        voll = len(stuecke)
        while len(stuecke) > 1 and len(stuecke[-1]) > 3 and not re.search(r"\d", stuecke[-1]):
            stuecke.pop()
        behalten.append("".join(stuecke))
        if len(stuecke) < voll:  # nach dem Wort kommt keine Nummer mehr („… 5“ ist die Hausnummer)
            break
    return " ".join(behalten)


KOPF_NUMMER = re.compile(
    r"^(rechnung|rechn|re\b|beleg|bestell|auftrag|invoice|order)", re.IGNORECASE
)
KOPF_KUNDE = re.compile(r"^(kunden|kd\b|vertrag|mandat)", re.IGNORECASE)


def _kopfzeilen(inhalt: str) -> list[tuple[str, str, str, str]]:
    """Tabellenkopf über den Werten („Rechnungsnr.: Kundennr.: Datum:“, darunter die Werte in
    derselben Reihenfolge): die Nummern nach ihrer Spalte."""
    funde = []
    zeilen = inhalt.splitlines()
    for nr, zeile in enumerate(zeilen[:-1]):
        kopf = [t.strip() for t in zeile.split(":") if t.strip()]
        werte = zeilen[nr + 1].split()
        if (len(kopf) < 2 or not zeile.rstrip().endswith(":") or any(len(t) > 24 for t in kopf)
                or len(werte) < len(kopf)):  # fmt: skip
            continue
        funde += _spalten(kopf, werte)
    # Kopf ohne Doppelpunkte („Belegnummer Kundennummer“): die Werte stehen in einer Zeile daneben
    for nr, zeile in enumerate(zeilen):
        kopf = zeile.split()
        if not 2 <= len(kopf) <= 5 or not all(
            (KOPF_NUMMER.match(t) or KOPF_KUNDE.match(t))
            and re.search(r"(nr|nummer|no)\.?$", t, re.IGNORECASE)
            for t in kopf
        ):
            continue
        for nah in sorted(
            range(max(0, nr - 3), min(len(zeilen), nr + 4)), key=lambda n: abs(n - nr)
        ):
            werte = zeilen[nah].split()
            if nah != nr and len(werte) == len(kopf) and all(re.search(r"\d{3}", w) for w in werte):
                funde += _spalten(kopf, werte)
                break
    return funde


def _spalten(kopf: list[str], werte: list[str]) -> list[tuple[str, str, str, str]]:
    funde = []
    for marke, wert in zip(kopf, werte, strict=False):
        if KOPF_NUMMER.match(marke) and re.search(r"(nr|nummer|no)\.?$", marke, re.IGNORECASE):
            funde.append(("rechnung", marke, wert, ""))
        elif KOPF_KUNDE.match(marke):
            funde.append(("kunden", marke, wert, ""))
    return funde


def _zahl(vor: str, nach: str) -> Decimal | None:
    try:
        betrag = Decimal(re.sub(r"[.\s]", "", vor) + "." + nach)
    except InvalidOperation:
        return None
    return betrag if Decimal("0.50") <= betrag < Decimal("1000000") else None


def merkmale(inhalt: str, dateiname: str = "") -> dict:
    """Woran sich die Buchung erkennen lässt: ``nummern`` (hinter „Rechnungsnr.“ o. Ä., zuerst),
    ``weitere`` (andere Zeichenfolgen mit Ziffern, auch aus dem Dateinamen), ``betraege``
    (``gesamt`` = hinter „Summe“, „Gesamt“ …), ``ibans`` und ``datum``."""
    nummern: list[str] = []
    dauer: list[str] = []
    funde = [(t.group(1), t.group(1) + t.group(2), t.group(4), inhalt[:t.start()][-14:])
             for t in MARKE.finditer(inhalt)]  # fmt: skip
    funde += [("rechnung", "rechnung", t.group(1), "") for t in RECHNUNG_ZAHL.finditer(inhalt)]
    funde += _kopfzeilen(inhalt)
    for art, marke, wert, davor in funde:
        if KEINE_NUMMER.search(marke) or KEINE_NUMMER.search(davor.split("\n")[-1][-10:]):
            continue  # Steuernummer, Handelsregister, Artikelnummer …
        roh = _nur_nummer(wert.split("  ")[0].split("\n")[0])
        if DATUM.fullmatch(roh.strip(". ")):
            continue  # „Rechnungsdatum: 17.07.2026“ ist keine Nummer
        kern = _kern(roh)
        if KENNUNG.fullmatch(roh.strip(". ")) or re.fullmatch(r"DE\d{7,11}", kern):
            continue  # Umsatzsteuer-, WEEE-, Steuernummer
        # eine Nummer hat Ziffern; ein angehängtes Wort („Datum“) fällt weg
        kern = re.sub(r"(DATUM|VOM|KUNDE|SEITE).*$", "", kern)
        if len(kern) < 4 or sum(c.isdigit() for c in kern) < 3:
            continue
        ziel = dauer if art.lower().startswith(DAUERNUMMER) else nummern
        if kern not in ziel:
            ziel.append(kern)
    dauer = [n for n in dauer if n not in nummern]
    ibans = []
    for treffer in IBAN.finditer(inhalt.upper()):
        iban = iban_normal(treffer.group(1))
        if 15 <= len(iban) <= 34 and iban not in ibans:
            ibans.append(iban)
    datum = rechnungsdatum(inhalt)
    betraege: list[str] = []
    gesamt: list[str] = []
    for zeile in inhalt.splitlines():
        for vor, nach in BETRAG.findall(zeile):
            betrag = _zahl(vor, nach)
            if betrag is None:
                continue
            wert = f"{betrag:.2f}"
            if wert not in betraege:
                betraege.append(wert)
            teil_davon = KEIN_GESAMT.search(zeile) and not MIT_STEUER.search(zeile)
            if GESAMT.search(zeile) and not teil_davon and wert not in gesamt:
                gesamt.append(wert)
    weitere: list[str] = []
    ohne = set(nummern) | set(dauer) | {_kern(i) for i in ibans}
    for wort in WORT.findall(inhalt + "\n" + dateiname.rsplit(".", 1)[0].replace("_", " ")):
        kern = _kern(wort)
        if (len(kern) >= 6 and sum(c.isdigit() for c in kern) >= 5 and kern not in ohne
                and kern not in weitere and not DATUM.fullmatch(wort.strip("."))
                and not any(kern in i for i in ibans)):  # fmt: skip
            weitere.append(kern)
    return {
        "nummern": nummern[:NUMMERN_HOECHSTENS], "dauer": dauer[:NUMMERN_HOECHSTENS],
        "weitere": weitere[:NUMMERN_HOECHSTENS],
        "betraege": betraege[:BETRAEGE_HOECHSTENS], "gesamt": gesamt[:BETRAEGE_HOECHSTENS],
        "brutto": [f"{b:.2f}" for b in brutto([Decimal(b) for b in betraege])][:5],
        "ibans": ibans[:5], "datum": datum.isoformat() if datum else "", "stand": STAND,
    }  # fmt: skip


def lesen(beleg: Beleg, inhalt: str | None = None) -> dict:
    """Liest die Rechnung und merkt sich ihre Merkmale am Beleg (nicht den Text). Danach heißt
    die Datei nach `neuer_name()`. ``inhalt``: der Text, wenn er schon gelesen ist (Hochladen)."""
    if inhalt is None:
        daten = privatdateien.lesen(Beleg.ORDNER, beleg.datei) or b""
        inhalt = text(daten, beleg.datei_typ) if daten else ""
    # der Name, unter dem die Datei hochgeladen wurde, bleibt gemerkt: An ihm erkennt bintafeln
    # dieselbe Datei wieder, und sein Anfang nennt oft den Händler
    vorher = (beleg.erkannt or {}).get("name_vorher") or beleg.dateiname
    eigene = _eigene_woerter()
    beleg.erkannt = merkmale(inhalt, vorher) | {
        "namen": namen_im_text(inhalt), "haendler": haendler(inhalt, eigene), "name_vorher": vorher,
    }  # fmt: skip
    beleg.dateiname = neuer_name(beleg.erkannt, vorher)[:200]
    beleg.gelesen_am = timezone.now()
    beleg.save(update_fields=["erkannt", "gelesen_am", "dateiname"])
    return beleg.erkannt


FORM_AM_ENDE = re.compile(r"\s+" + RECHTSFORM.pattern.split(")(", 1)[1].rsplit(")(", 1)[0] + "$")
KEIN_ANFANG = re.compile(
    r"\b(rechnung|rechnungen|rg|beleg|vom|scan|doc|image|img)\b", re.IGNORECASE
)


def neuer_name(m: dict, vorher: str) -> str:
    """Der Name, den eine gelesene Rechnung bekommt: Händler, Datum, Betrag, Rechnungsnummer –
    „Musterhandel 2026-03-12 119,00 EUR Nr 565001.pdf“. Ohne erkannten Händler der Anfang des
    bisherigen Namens (bis zur ersten Ziffer); ohne Datum und Betrag bleibt der Name."""
    stamm, _, endung = vorher.rpartition(".")
    if not stamm:
        stamm, endung = vorher, ""
    summe = _eine_summe(m)
    if not (m.get("datum") or summe):
        return vorher
    wer = FORM_AM_ENDE.sub("", m.get("haendler") or "").strip()
    if not wer:
        wer = re.match(r"[^\d#]*", stamm.replace("_", " ")).group(0)
        wer = KEIN_ANFANG.sub("", wer).strip(" -.")
    teile = [wer[:40]] if wer else []
    if m.get("datum"):
        teile.append(m["datum"])
    if summe:
        teile.append(f"{summe:.2f} EUR".replace(".", ","))
    if m.get("nummern"):
        teile.append("Nr " + m["nummern"][0][:24])
    name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|#\n\r\t]', " ", " ".join(teile))).strip(" .")
    return f"{name}.{endung.lower()}" if endung else name


def ungelesene(alle: bool = False):
    """Noch nicht gelesen – oder mit einer älteren Fassung der Merkmale. ``alle``: auch Belege,
    die schon an einer Buchung hängen (für das Umbenennen)."""
    belege = Beleg.objects.all() if alle else Beleg.objects.filter(umsatz__isnull=True)
    return belege.filter(
        Q(gelesen_am__isnull=True) | Q(erkannt__stand__isnull=True) | ~Q(erkannt__stand=STAND)
    )


def gelesene():
    return Beleg.objects.filter(umsatz__isnull=True, gelesen_am__isnull=False, erkannt__stand=STAND)


def naechste_lesen(anzahl: int = JE_AUFRUF, alle: bool = False) -> int:
    """Liest die nächsten noch nicht gelesenen Rechnungen (``alle``: auch schon zugeordnete) und
    benennt sie um; liefert, wie viele danach noch warten."""
    for beleg in ungelesene(alle).order_by("hochgeladen_am", "pk")[:anzahl]:
        lesen(beleg)
    return ungelesene(alle).count()


def gleich_lesen(beleg: Beleg, daten: bytes) -> None:
    """Beim Hochladen: Ein PDF mit eigenem Text wird sofort gelesen und umbenannt. Scans und
    Fotos brauchen die Texterkennung (Sekunden je Seite) und warten auf „Rechnungen lesen“."""
    if beleg.datei_typ != "application/pdf":
        return
    try:
        inhalt = pdf_text(daten)
    except Exception:  # noqa: BLE001 – ein beschädigtes PDF bleibt einfach ungelesen
        return
    if len(inhalt.strip()) >= 20:
        lesen(beleg, inhalt)


# --- Vorschlag ------------------------------------------------------------------------------------


@dataclass
class Kandidat:
    umsatz: Umsatz
    gruende: list[str]
    sicher: bool  # Rechnungsbetrag und Nummer/IBAN – oder nah am Datum Name bzw. Teil der Nummer
    rang: int = 0
    wahrscheinlich: bool = False  # Rechnungsbetrag und nah am Rechnungsdatum
    abstand: int = 9999  # Tage zwischen Rechnungsdatum und Buchung
    nummer: bool = False  # die Rechnungs- oder Bestellnummer steht im Verwendungszweck

    @property
    def text(self) -> str:
        return ", ".join(self.gruende)


@dataclass
class Vorschlag:
    beleg: Beleg
    kandidaten: list[Kandidat] = field(default_factory=list)
    gewaehlt: int | None = None  # pk des Umsatzes
    haken: bool = False  # eindeutig: genau eine sichere Buchung – oder eine klar die beste
    mehrere: bool = False  # mehrere gleich gute: die dem Rechnungsdatum nächste ist vorgewählt
    erkannt: str = ""
    doppelt: Beleg | None = None  # dieselbe Datei ist schon da (zugeordnet oder früher hochgeladen)
    # mehrere Rechnungen ergeben zusammen eine Buchung: die anderen Rechnungen dieser Buchung
    zusammen: list[Beleg] = field(default_factory=list)
    summe: Decimal | None = None
    # die sicher passende Buchung hat schon einen Beleg: vermutlich dieselbe Rechnung noch einmal
    belegt: Umsatz | None = None


TEIL = 6  # so viele Zeichen einer Nummer müssen im Verwendungszweck wiederkehren


def _teil(nummer: str, zweck: str) -> bool:
    """Ein Stück der Nummer steht im Verwendungszweck – Banken und Zahlende kürzen Nummern."""
    return any(nummer[i : i + TEIL] in zweck for i in range(len(nummer) - TEIL + 1))


def rechnungsbetraege(m: dict) -> list[Decimal]:
    """Was zu zahlen war: die Beträge hinter „Gesamt“, „Summe“ … und der höchste der Rechnung.
    Einzelne Posten zählen nicht – sie passen zufällig zu irgendeiner Buchung."""
    gesamt = [Decimal(b) for b in m.get("gesamt", [])]
    gesamt += [Decimal(b) for b in m.get("brutto", [])[:1] if Decimal(b) not in gesamt]
    alle = [Decimal(b) for b in m.get("betraege", [])]
    hoechster = [max(alle)] if alle else []
    return gesamt + [b for b in hoechster if b not in gesamt]


def _beschreiben(m: dict, gebucht: Decimal | None = None) -> str:
    teile = [m["haendler"]] if m.get("haendler") else []
    if m.get("nummern"):
        teile.append("Nr. " + ", ".join(m["nummern"][:2]))
    if m.get("dauer"):
        teile.append("Kundennr. " + m["dauer"][0])
    # gezeigt wird der Betrag, der zur vorgewählten Buchung passt; sonst der höchste hinter
    # „Gesamt“ (brutto), nur ohne ihn der höchste der Rechnung
    summe = gebucht if gebucht is not None and gebucht in rechnungsbetraege(m) else _eine_summe(m)
    if summe:
        teile.append(f"{summe:.2f} €".replace(".", ","))
    if m.get("datum"):
        teile.append(f"{dt.date.fromisoformat(m['datum']):%d.%m.%Y}")
    return " · ".join(teile)


def vorschlagen(beleg: Beleg, eigene: set[str] | None = None) -> Vorschlag:
    """Die Buchungen, die zu dieser Rechnung passen könnten – die sicherste zuerst, bei gleichem
    Rang die dem Rechnungsdatum nächste. Der Rechnungsbetrag (nie ein einzelner Posten) muss
    stimmen, sonst gibt es keinen Vorschlag: Ein krummer Betrag kommt selten zweimal vor. Stimmt
    nur er, muss die Buchung nah am Rechnungsdatum liegen. **Sicher** ist eine Buchung, wenn der
    Betrag stimmt und dazu die Nummer oder die IBAN – oder, nah am Rechnungsdatum, der Name oder
    ein Stück der Nummer. Angehakt wird, wenn genau eine Buchung sicher ist oder eine klar die
    beste; vorgewählt (ohne Haken) die dem Rechnungsdatum nächste von mehreren gleich guten, sonst
    die einzige, die im Betrag und im Zeitraum passt. Buchungen, die schon einen Beleg haben,
    werden nicht angeboten; passt eine von ihnen sicher und keine freie, steht sie in `belegt` –
    dann ist die Rechnung vermutlich doppelt hochgeladen, und nichts wird vorgewählt."""
    m = beleg.erkannt or {}
    v = Vorschlag(beleg, erkannt=_beschreiben(m))
    betraege = rechnungsbetraege(m)
    nummern, weitere, ibans = m.get("nummern", []), m.get("weitere", []), set(m.get("ibans", []))
    dauer = m.get("dauer", [])
    if not betraege:
        return v  # ohne Rechnungsbetrag kein Vorschlag
    eigene = _eigene_woerter() if eigene is None else eigene
    namen = _namen(beleg, eigene)
    # Der Betrag muss stimmen: Eine Kundennummer steht in jeder Zahlung an denselben Empfänger
    suche = Q(betrag__in=betraege) | Q(betrag__in=[-b for b in betraege])
    datum = dt.date.fromisoformat(m["datum"]) if m.get("datum") else None
    belegt_abstand = 0
    for u in _buchungen().filter(suche).prefetch_related("belege").order_by("-datum")[:400]:
        zweck = _kern(u.zweck or "")
        nummer = next((n for n in nummern if n in zweck), None)
        # Kunden-, Vertrags- und Mandatsnummer stehen in jeder Zahlung an diesen Empfänger: Sie
        # zählen wie der Name – sicher erst zusammen mit dem Rechnungsdatum
        kunde = next((n for n in dauer if n in zweck), None)
        weitere_nr = None if nummer else next((n for n in weitere if n in zweck), None)
        iban = bool(u.iban) and iban_normal(u.iban) in ibans
        passt = True  # nur Buchungen mit dem Rechnungsbetrag kommen in Frage
        name = sorted(namen & _woerter(u.name or ""))
        abstand = abs((u.datum - datum).days) if datum else 9999
        im_fenster = datum is not None and (
            datum - dt.timedelta(days=TAGE_VORHER) <= u.datum
            <= datum + dt.timedelta(days=TAGE_NACHHER)
        )  # fmt: skip
        hat_nummer = bool(nummer or weitere_nr)
        teil = None if hat_nummer else next((n for n in nummern + weitere if _teil(n, zweck)), None)
        if u.belege.all():
            # hat schon einen Beleg: wird nicht noch einmal angeboten. Passt sie sicher, ist die
            # Rechnung vermutlich ein zweites Mal hochgeladen (andere Datei, gleicher Inhalt)
            passend = hat_nummer or iban or (im_fenster and (name or teil or kunde))
            if passend and (v.belegt is None or abstand < belegt_abstand):
                v.belegt, belegt_abstand = u, abstand
            continue
        if (
            not hat_nummer
            and not iban
            and not (im_fenster or (datum is None and (name or teil or kunde)))
        ):
            continue  # nur der Betrag, und zeitlich nicht bei der Rechnung: kein Vorschlag
        if u.betrag > 0 and not (hat_nummer or iban or name or teil or kunde):
            # ein Eingang mit demselben Betrag am selben Tag ist meist eine Spende: Rechnungen
            # gehören zu Ausgaben – zu einem Eingang nur, wenn Name oder Nummer dafür sprechen
            continue
        gruende = []
        if hat_nummer:
            gruende.append(f"Nummer {nummer or weitere_nr} im Verwendungszweck")
        elif teil:
            gruende.append(f"Teil der Nummer {teil} im Verwendungszweck")
        if kunde:
            gruende.append(f"Kundennummer {kunde} im Verwendungszweck")
        if passt:
            gruende.append("Rechnungsbetrag stimmt")
        if iban:
            gruende.append("IBAN stimmt")
        if name:
            gruende.append("Name stimmt")
        if datum and not im_fenster:
            gruende.append(f"{abstand} Tage vom Rechnungsdatum")
        if im_fenster:
            gruende.append("nah am Rechnungsdatum")
        sicher = passt and (hat_nummer or iban or (im_fenster and bool(name or teil or kunde)))
        wahrscheinlich = passt and im_fenster
        rang = (16 * sicher + 8 * wahrscheinlich + 4 * bool(nummer) + 2 * bool(weitere_nr or iban)
                + 2 * passt + 2 * bool(name or kunde) + im_fenster)  # fmt: skip
        v.kandidaten.append(Kandidat(u, gruende, sicher, rang, wahrscheinlich, abstand, hat_nummer))
    v.kandidaten.sort(key=lambda k: (-k.rang, k.abstand, -k.umsatz.datum.toordinal()))
    sichere = [k for k in v.kandidaten if k.sicher]
    wahrscheinliche = [k for k in v.kandidaten if k.wahrscheinlich and not k.sicher]
    v.kandidaten = v.kandidaten[:KANDIDATEN]
    if sichere:
        v.belegt = None  # eine freie Buchung passt sicher: dann ist es eine zweite Zahlung
    if v.belegt is not None:
        pass  # nichts vorwählen: erst klären, ob die Rechnung doppelt ist
    elif len(sichere) == 1 or (len(sichere) > 1 and sichere[0].rang > sichere[1].rang):
        v.gewaehlt, v.haken = sichere[0].umsatz.pk, True
    elif sichere and sichere[0].abstand < sichere[1].abstand and sichere[0].umsatz.betrag < 0:
        # gleich gute Zahlungen an denselben Empfänger (jeden Monat derselbe Betrag): Die dem
        # Rechnungsdatum nächste ist gemeint
        v.gewaehlt, v.haken = sichere[0].umsatz.pk, True
    elif sichere:
        # mehrere gleich gute am selben Tag (z. B. dieselbe Zahlung doppelt gebucht): die erste
        # ist vorgewählt – entscheiden muss der Mensch
        v.gewaehlt, v.mehrere = sichere[0].umsatz.pk, True
    elif len(wahrscheinliche) == 1:
        v.gewaehlt = wahrscheinliche[0].umsatz.pk  # vorgewählt, aber ohne Haken
    gebucht = next((abs(k.umsatz.betrag) for k in v.kandidaten if k.umsatz.pk == v.gewaehlt), None)
    v.erkannt = _beschreiben(m, gebucht)
    return v


TAGE_ZUSAMMEN = 5  # so nah liegen Rechnungen beieinander, die zusammen abgebucht werden
ZUSAMMEN_HOECHSTENS = 6  # so viele Rechnungen in einer Buchung
GRUPPE_HOECHSTENS = 12  # mehr Rechnungen in wenigen Tagen: zu viele Möglichkeiten, kein Vorschlag


def _eine_summe(m: dict) -> Decimal | None:
    """Der eine Betrag einer Rechnung: der höchste hinter „Gesamt“ oder der höchste, der sich als
    Brutto nachrechnen lässt – sonst der höchste der Rechnung."""
    betraege = [Decimal(b) for b in m.get("gesamt", []) + m.get("brutto", [])[:1]]
    betraege = betraege or rechnungsbetraege(m)
    return max(betraege) if betraege else None


def _bezug(beleg: Beleg, umsatz: Umsatz, eigene: set[str]) -> bool:
    """Name oder eine Nummer der Rechnung kehrt in der Buchung wieder."""
    m = beleg.erkannt or {}
    namen = _namen(beleg, eigene)
    zweck = _kern(umsatz.zweck or "")
    alle = m.get("nummern", []) + m.get("weitere", []) + m.get("dauer", [])
    return bool(namen & _woerter(umsatz.name or "")) or any(
        n in zweck or _teil(n, zweck) for n in alle
    )


def _nummer_bezug(beleg: Beleg, umsatz: Umsatz) -> bool:
    m = beleg.erkannt or {}
    zweck = _kern(umsatz.zweck or "")
    return any(n in zweck or _teil(n, zweck) for n in m.get("nummern", []) + m.get("weitere", []))


def _buchungen():
    """Buchungen, zu denen es eine Rechnung geben kann: keine Gebühren des Zahlungsdienstes (sie
    stehen bei ihrer Zahlung), keine Gegenbuchungen und Umbuchungen, keine Spenden."""
    return (
        Umsatz.objects.filter(gebuehr_zu__isnull=True, spende__isnull=True, teile__isnull=True)
        .exclude(stand=Umsatz.Stand.SPENDE)
        .exclude(umbuchung=True)
        .exclude(ausgleich=True)
        .exclude(zweck__iregex=r"^\s*gebühr zu")
    )


def _gleicher_inhalt(m: dict) -> tuple | None:
    """Woran dieselbe Rechnung als andere Datei zu erkennen ist (Scan und PDF, zwei Ordner):
    Rechnungsnummer und Betrag – nur, wenn beide gelesen sind. Das Datum zählt nicht mit: Auf
    einem Scan wird es leicht anders gelesen."""
    summe = _eine_summe(m)
    if not (m.get("nummern") and summe):
        return None
    return m["nummern"][0], str(summe)


def _namen(beleg: Beleg, eigene: set[str]) -> set[str]:
    """Wörter, an denen sich der Absender erkennen lässt: aus der Rechnung (soweit sie im Namen
    einer Buchung vorkommen), der erkannte Händler und der Name der hochgeladenen Datei."""
    m = beleg.erkannt or {}
    datei = (m.get("name_vorher") or beleg.dateiname or "").rsplit(".", 1)[0]
    return (set(m.get("namen", [])) | _woerter(m.get("haendler", "")) | _woerter(datei)) - eigene


def _gehoert_zusammen(belege: list[Beleg], umsatz: Umsatz, eigene: set[str]) -> bool:
    """Die Summe allein sagt nichts – Beträge passen zufällig zusammen. Jede Rechnung muss zur
    Buchung gehören: Name oder Nummer kehren dort wieder, oder die Nummer einer anderen Rechnung
    desselben Absenders (gemeinsames Namenswort) steht im Verwendungszweck."""
    anker = [b for b in belege if _nummer_bezug(b, umsatz)]
    return all(
        _bezug(b, umsatz, eigene) or any(_namen(b, eigene) & _namen(a, eigene) for a in anker)
        for b in belege
    )


def _zusammen(liste: list[Vorschlag], eigene: set[str]) -> None:
    """Mehrere Rechnungen aus wenigen Tagen, die zusammen genau den Betrag einer Buchung ergeben
    (Bestellungen im Versandhandel werden gesammelt abgebucht): Alle bekommen diese Buchung
    vorgewählt. Nur, wenn es genau eine solche Zusammenstellung gibt – Summen passen sonst zu oft
    zufällig – und nur, wenn jede Rechnung auch nach Name oder Nummer zur Buchung gehört
    (`_gehoert_zusammen()`); die Summe allein ist kein Vorschlag."""
    from itertools import combinations

    offen = []
    for v in liste:
        m = v.beleg.erkannt or {}
        if v.doppelt or v.belegt or v.haken or not m.get("datum") or _eine_summe(m) is None:
            continue
        offen.append((dt.date.fromisoformat(m["datum"]), _eine_summe(m), v))
    offen.sort(key=lambda e: (e[0], e[2].beleg.pk))
    gruppen: list[list] = []
    for eintrag in offen:
        if gruppen and (eintrag[0] - gruppen[-1][-1][0]).days <= TAGE_ZUSAMMEN:
            gruppen[-1].append(eintrag)
        else:
            gruppen.append([eintrag])
    fund: dict[int, list] = {}  # Umsatz → passende Zusammenstellungen
    umsaetze: dict[int, Umsatz] = {}
    for gruppe in gruppen:
        if not 2 <= len(gruppe) <= GRUPPE_HOECHSTENS:
            continue
        von = gruppe[0][0] - dt.timedelta(days=TAGE_VORHER)
        bis = gruppe[-1][0] + dt.timedelta(days=TAGE_NACHHER)
        nach_betrag: dict[Decimal, list[Umsatz]] = {}
        for u in _buchungen().filter(datum__range=(von, bis), belege__isnull=True):
            nach_betrag.setdefault(abs(u.betrag), []).append(u)
        for anzahl in range(2, min(ZUSAMMEN_HOECHSTENS, len(gruppe)) + 1):
            for teil in combinations(gruppe, anzahl):
                for u in nach_betrag.get(sum(e[1] for e in teil), []):
                    # jede Rechnung muss für sich zeitlich zur Buchung passen
                    vor, nach = dt.timedelta(days=TAGE_VORHER), dt.timedelta(days=TAGE_NACHHER)
                    zeitlich = all(e[0] - vor <= u.datum <= e[0] + nach for e in teil)
                    if zeitlich and _gehoert_zusammen([e[2].beleg for e in teil], u, eigene):
                        fund.setdefault(u.pk, []).append(teil)
                        umsaetze[u.pk] = u
    # eindeutig nur: eine Zusammenstellung je Buchung, jede Rechnung in nur einer
    einzig = {pk: teile[0] for pk, teile in fund.items() if len(teile) == 1}
    wie_oft: dict[int, int] = {}
    for teil in einzig.values():
        for e in teil:
            wie_oft[e[2].beleg.pk] = wie_oft.get(e[2].beleg.pk, 0) + 1
    for pk, teil in einzig.items():
        if any(wie_oft[e[2].beleg.pk] > 1 for e in teil):
            continue
        u = umsaetze[pk]
        summe = sum(e[1] for e in teil)
        haken = True  # vorgeschlagen wird nur, was auch nach Name oder Nummer zusammengehört
        for _datum, _betrag, v in teil:
            grund = f"zusammen mit {len(teil) - 1} weiteren Rechnungen ergibt sich der Betrag"
            if len(teil) == 2:
                grund = "zusammen mit einer weiteren Rechnung ergibt sich der Betrag"
            v.kandidaten = [Kandidat(u, [grund], haken, 100)] + [
                k for k in v.kandidaten if k.umsatz.pk != u.pk
            ][: KANDIDATEN - 1]
            v.gewaehlt, v.haken, v.mehrere = u.pk, haken, False
            v.zusammen = [e[2].beleg for e in teil if e[2] is not v]
            v.summe = summe
            v.erkannt = _beschreiben(v.beleg.erkannt or {})


def vorschlaege() -> list[Vorschlag]:
    """Vorschläge für alle gelesenen, nicht zugeordneten Rechnungen. Zwei Rechnungen bekommen
    dieselbe Buchung nur angehakt, wenn bei jeder die Nummer im Verwendungszweck steht – sonst
    entscheidet der Mensch. Dieselbe Rechnung als andere Datei ist doppelt
    (`_gleicher_inhalt()`)."""
    eigene = _eigene_woerter()
    from apps.bank import rechnungen

    liste = []
    # dieselbe Rechnung als andere Datei: Die zuerst hochgeladene zählt, die späteren sind doppelt
    inhalt: dict[tuple, Beleg] = {}
    for b in Beleg.objects.filter(erkannt__stand=STAND).order_by("pk"):
        kennung = _gleicher_inhalt(b.erkannt or {})
        if kennung and (kennung not in inhalt or (b.umsatz_id and not inhalt[kennung].umsatz_id)):
            inhalt[kennung] = b
    for beleg in gelesene().order_by("-hochgeladen_am", "-pk"):
        # dieselbe Datei noch einmal hochgeladen: kein Vorschlag, nur der Hinweis
        vorher = (beleg.erkannt or {}).get("name_vorher") or beleg.dateiname
        schon = rechnungen.gleiche_datei(vorher, beleg.groesse_vorher, ausser=beleg.pk)
        if schon is None or not (schon.umsatz_id or schon.pk < beleg.pk):
            schon = inhalt.get(_gleicher_inhalt(beleg.erkannt or {}))
            schon = schon if schon is not None and schon.pk != beleg.pk else None
        if schon is not None:
            liste.append(Vorschlag(beleg, erkannt=_beschreiben(beleg.erkannt or {}), doppelt=schon))
        else:
            liste.append(vorschlagen(beleg, eigene))
    _zusammen(liste, eigene)
    oft: dict[int, int] = {}
    gezaehlt: set[int] = set()
    for v in liste:
        if v.haken and not (v.zusammen and v.gewaehlt in gezaehlt):
            oft[v.gewaehlt] = oft.get(v.gewaehlt, 0) + 1
            if v.zusammen:
                gezaehlt.add(v.gewaehlt)  # eine Gruppe zählt für ihre Buchung nur einmal
    for v in liste:
        # Mehrere Rechnungen an einer Buchung bleiben angehakt, wenn bei jeder die eigene Nummer
        # im Verwendungszweck steht (Rechnung und Lieferschein, zwei Rechnungen in einer Zahlung)
        mit_nummer = any(k.nummer for k in v.kandidaten if k.umsatz.pk == v.gewaehlt)
        if v.haken and oft[v.gewaehlt] > 1 and not (mit_nummer or v.zusammen):
            v.haken = False
    return liste
