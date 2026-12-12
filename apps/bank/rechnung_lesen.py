"""Rechnungen lesen und Buchungen dazu vorschlagen (ADR 0273, Nachtrag).

Aus einer hochgeladenen Rechnung liest bintafeln den Text – bei einem PDF mit Text direkt, sonst
über die Texterkennung auf dem Server (Tesseract) – und merkt sich nur, woran sich eine Buchung
erkennen lässt: Nummern (Rechnungs-, Bestell-, Kundennummer), Beträge, IBAN und Datum. Der Text
selbst wird nicht gespeichert. Daraus entsteht ein Vorschlag je Rechnung; zugeordnet wird erst,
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
TAGE_VORHER, TAGE_NACHHER = 30, 200  # Buchung um das Rechnungsdatum (Vorkasse bis späte Zahlung)

BETRAG = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.\s]\d{3})+|\d+)[,.](\d{2})(?!\d|[.,]\d)")
IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?)\b")
DATUM = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b")
WORT = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-_.]{3,29}")
# was vor einer Nummer steht, die im Verwendungszweck einer Überweisung wiederkehrt
MARKE = re.compile(
    r"(rechnung|rechn\.?|re\.?|beleg|bestell|auftrag|kunden|vertrag|vorgang|invoice|order"
    r"|referenz|aktenzeichen|kassenzeichen|mandat)[a-zäöü\-\s.]{0,14}(nr\.?|nummer|no\.?|#|:)"
    r"[\s:#.]*([A-Za-z0-9][A-Za-z0-9/\-_. ]{2,29})",
    re.IGNORECASE,
)
GESAMT = re.compile(
    r"(gesamt|summe|endbetrag|rechnungsbetrag|zahlbetrag|zu zahlen|brutto|total|betrag)",
    re.IGNORECASE,
)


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


def text(daten: bytes, typ: str) -> str:
    """Der Text der ersten Seiten: aus dem PDF selbst, sonst über die Texterkennung. Leer, wenn
    sich nichts lesen lässt (oder die Texterkennung fehlt)."""
    from PIL import Image

    try:
        if typ != "application/pdf":
            return _ocr(Image.open(io.BytesIO(daten))) if texterkennung_vorhanden() else ""
        from pypdf import PdfReader

        seiten = PdfReader(io.BytesIO(daten)).pages[:SEITEN]
        gelesen = "\n".join((s.extract_text() or "") for s in seiten)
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


def _kern(wert: str) -> str:
    """Nur Buchstaben und Ziffern, groß – so stehen Nummern im Verwendungszweck oft ohne Striche."""
    return re.sub(r"[^A-Z0-9]", "", wert.upper())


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
    for treffer in MARKE.finditer(inhalt):
        kern = _kern(treffer.group(3).split("  ")[0].split("\n")[0])
        # eine Nummer hat Ziffern; ein angehängtes Wort („Datum“) fällt weg
        kern = re.sub(r"(DATUM|VOM|KUNDE|SEITE).*$", "", kern)
        if len(kern) >= 4 and sum(c.isdigit() for c in kern) >= 3 and kern not in nummern:
            nummern.append(kern)
    ibans = []
    for treffer in IBAN.finditer(inhalt.upper()):
        iban = iban_normal(treffer.group(1))
        if 15 <= len(iban) <= 34 and iban not in ibans:
            ibans.append(iban)
    daten = []
    for tag, monat, jahr in DATUM.findall(inhalt):
        try:
            datum = dt.date(int(jahr) + (2000 if len(jahr) == 2 else 0), int(monat), int(tag))
        except ValueError:
            continue
        if dt.date(2000, 1, 1) <= datum <= timezone.localdate() + dt.timedelta(days=60):
            daten.append(datum)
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
            if GESAMT.search(zeile) and wert not in gesamt:
                gesamt.append(wert)
    weitere: list[str] = []
    ohne = set(nummern) | {_kern(i) for i in ibans}
    for wort in WORT.findall(inhalt + "\n" + dateiname.rsplit(".", 1)[0].replace("_", " ")):
        kern = _kern(wort)
        if (len(kern) >= 6 and sum(c.isdigit() for c in kern) >= 5 and kern not in ohne
                and kern not in weitere and not DATUM.fullmatch(wort.strip("."))
                and not any(kern in i for i in ibans)):  # fmt: skip
            weitere.append(kern)
    return {
        "nummern": nummern[:NUMMERN_HOECHSTENS], "weitere": weitere[:NUMMERN_HOECHSTENS],
        "betraege": betraege[:BETRAEGE_HOECHSTENS], "gesamt": gesamt[:BETRAEGE_HOECHSTENS],
        "ibans": ibans[:5], "datum": min(daten).isoformat() if daten else "",
    }  # fmt: skip


def lesen(beleg: Beleg) -> dict:
    """Liest die Rechnung und merkt sich ihre Merkmale am Beleg (nicht den Text)."""
    daten = privatdateien.lesen(Beleg.ORDNER, beleg.datei) or b""
    beleg.erkannt = merkmale(text(daten, beleg.datei_typ) if daten else "", beleg.dateiname)
    beleg.gelesen_am = timezone.now()
    beleg.save(update_fields=["erkannt", "gelesen_am"])
    return beleg.erkannt


def ungelesene():
    return Beleg.objects.filter(umsatz__isnull=True, gelesen_am__isnull=True)


def naechste_lesen(anzahl: int = JE_AUFRUF) -> int:
    """Liest die nächsten noch nicht gelesenen, nicht zugeordneten Rechnungen; liefert, wie viele
    danach noch warten."""
    for beleg in ungelesene().order_by("hochgeladen_am", "pk")[:anzahl]:
        lesen(beleg)
    return ungelesene().count()


# --- Vorschlag ------------------------------------------------------------------------------------


@dataclass
class Kandidat:
    umsatz: Umsatz
    gruende: list[str]
    sicher: bool  # Betrag und dazu Nummer oder IBAN
    rang: int = 0

    @property
    def text(self) -> str:
        return ", ".join(self.gruende)


@dataclass
class Vorschlag:
    beleg: Beleg
    kandidaten: list[Kandidat] = field(default_factory=list)
    gewaehlt: int | None = None  # pk des Umsatzes
    haken: bool = False  # eindeutig: genau eine sichere Buchung
    erkannt: str = ""


def _beschreiben(m: dict) -> str:
    teile = []
    if m.get("nummern"):
        teile.append("Nr. " + ", ".join(m["nummern"][:2]))
    betraege = m.get("gesamt") or m.get("betraege") or []
    if betraege:
        hoechster = max(Decimal(b) for b in betraege)
        teile.append(f"{hoechster:.2f} €".replace(".", ","))
    if m.get("datum"):
        teile.append(f"{dt.date.fromisoformat(m['datum']):%d.%m.%Y}")
    return " · ".join(teile)


def vorschlagen(beleg: Beleg) -> Vorschlag:
    """Die Buchungen, die zu dieser Rechnung passen könnten – die sicherste zuerst. Vorgewählt
    und angehakt wird nur, wenn genau eine Buchung im Betrag und dazu in einer Nummer oder der
    IBAN übereinstimmt und noch keinen Beleg hat."""
    m = beleg.erkannt or {}
    v = Vorschlag(beleg, erkannt=_beschreiben(m))
    betraege = [Decimal(b) for b in m.get("betraege", [])]
    gesamt = {Decimal(b) for b in m.get("gesamt", [])}
    nummern, weitere, ibans = m.get("nummern", []), m.get("weitere", []), set(m.get("ibans", []))
    if not (betraege or nummern or weitere):
        return v
    suche = Q()
    if betraege:
        suche |= Q(betrag__in=betraege) | Q(betrag__in=[-b for b in betraege])
    for nummer in nummern[:10]:
        suche |= Q(zweck__icontains=nummer)
    datum = dt.date.fromisoformat(m["datum"]) if m.get("datum") else None
    for u in Umsatz.objects.filter(suche).prefetch_related("belege").order_by("-datum")[:400]:
        zweck = _kern(u.zweck or "")
        betrag = abs(u.betrag)
        nummer = next((n for n in nummern if n in zweck), None)
        weitere_nr = None if nummer else next((n for n in weitere if n in zweck), None)
        iban = bool(u.iban) and iban_normal(u.iban) in ibans
        passt = betrag in betraege
        if not (passt or nummer or weitere_nr):
            continue
        gruende = []
        if nummer or weitere_nr:
            gruende.append(f"Nummer {nummer or weitere_nr} im Verwendungszweck")
        if passt:
            gruende.append("Betrag stimmt" + (" (Gesamtbetrag)" if betrag in gesamt else ""))
        if iban:
            gruende.append("IBAN stimmt")
        hat_beleg = bool(u.belege.all())
        if hat_beleg:
            gruende.append("hat schon einen Beleg")
        im_fenster = datum is None or (
            datum - dt.timedelta(days=TAGE_VORHER) <= u.datum
            <= datum + dt.timedelta(days=TAGE_NACHHER)
        )  # fmt: skip
        sicher = passt and bool(nummer or weitere_nr or iban) and not hat_beleg
        rang = (8 * sicher + 4 * bool(nummer) + 2 * bool(weitere_nr or iban) + 2 * passt
                + (betrag in gesamt) + im_fenster - 4 * hat_beleg)  # fmt: skip
        if not sicher and not (nummer or weitere_nr) and not im_fenster:
            continue  # nur der Betrag, und zeitlich weit weg: kein Vorschlag
        v.kandidaten.append(Kandidat(u, gruende, sicher, rang))
    v.kandidaten.sort(key=lambda k: (-k.rang, -k.umsatz.datum.toordinal()))
    sichere = [k for k in v.kandidaten if k.sicher]
    v.kandidaten = v.kandidaten[:KANDIDATEN]
    if len(sichere) == 1:
        v.gewaehlt, v.haken = sichere[0].umsatz.pk, True
    elif v.kandidaten and v.kandidaten[0].rang > (v.kandidaten[1].rang if len(v.kandidaten) > 1
                                                  else -99):  # fmt: skip
        v.gewaehlt = v.kandidaten[0].umsatz.pk  # der beste steht vorn, aber ohne Haken
    return v


def vorschlaege() -> list[Vorschlag]:
    """Vorschläge für alle gelesenen, nicht zugeordneten Rechnungen. Zwei Rechnungen bekommen nie
    dieselbe Buchung angehakt – dann entscheidet der Mensch."""
    liste = [vorschlagen(b) for b in
             Beleg.objects.filter(umsatz__isnull=True, gelesen_am__isnull=False)
             .order_by("-hochgeladen_am", "-pk")]  # fmt: skip
    oft: dict[int, int] = {}
    for v in liste:
        if v.haken:
            oft[v.gewaehlt] = oft.get(v.gewaehlt, 0) + 1
    for v in liste:
        if v.haken and oft[v.gewaehlt] > 1:
            v.haken = False
    return liste
