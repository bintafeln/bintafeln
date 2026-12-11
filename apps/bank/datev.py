"""DATEV-Export der Buchungen für das Steuerbüro (ADR 0242).

Erzeugt einen Buchungsstapel im DATEV-Format (EXTF, Version 700, Datenkategorie 21): jeder
Kontoumsatz eines Kontos mit DATEV-Konto, auch die von Hand gebuchten der Konten ohne Bank. Die
Abrechnungen der Ausgabestellen, die in ein Konto ohne Bank gebucht wurden, stehen nicht als
Summe darin, sondern einzeln: die Einnahmen je Art und jede Ausgabe für sich.

Der Verein ist nicht umsatzsteuerpflichtig: kein BU-Schlüssel, keine Steuer. Konto ist immer das
Geldkonto (Kasse, Bank), Gegenkonto das Sachkonto; „S“ heißt Geld kam herein, „H“ Geld ging hinaus.
Die Sphäre geht als Kostenstelle (KOST1) mit, wenn die Tafel dafür Nummern eingetragen hat.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Prefetch
from django.utils import timezone

from apps.bank.models import Bankkonto, DatevEinstellungen, Kategorie, Umsatz
from apps.core.auswahl import SPHAEREN

NULL = Decimal("0.00")
SPALTEN = 125
# Spalten des Buchungsstapels, die bintafeln füllt (1 = erste Spalte)
UMSATZ, SOLL_HABEN, WKZ, KONTO, GEGENKONTO, BELEGDATUM, BELEGFELD1 = 1, 2, 3, 7, 8, 10, 11
BUCHUNGSTEXT, KOST1, FESTSCHREIBUNG = 14, 37, 114

# Vorschläge je Kontenrahmen – nur Konten, die in jedem Fall passen; alles andere legt das
# Steuerbüro fest. SKR 42 ist neu; dafür schlägt bintafeln nichts vor.
VORSCHLAEGE = {
    "03": {"kasse": "1000", "bank": "1200", "geldtransit": "1360", "ungeklaert": "1590"},
    "04": {"kasse": "1600", "bank": "1800", "geldtransit": "1460", "ungeklaert": "1370"},
    "49": {"kasse": "0920", "geldtransit": "0705"},
    "42": {},
}


class DatevFehler(ValueError):
    pass


@dataclass
class Zeile:
    datum: dt.date
    betrag: Decimal  # aus Sicht des Geldkontos: + Eingang, − Ausgang
    konto: str
    gegenkonto: str
    beleg: str
    text: str
    kost1: str = ""
    herkunft: str = "Kontoumsatz"
    umsatz: Umsatz | None = None
    fehlt: list[str] = field(default_factory=list)
    grund: str = ""  # warum dieses Gegenkonto – für die Anzeige an der Buchung
    sphaere: str = ""
    # woher das Gegenkonto kommt – daran setzt das Lernen an (``datev_lernen``): „e:<Feld>“ der
    # Einstellungen, „k:<pk>“ Kategorie, „a:<Art>“ Ausgabe der Abrechnungen, „u:<pk>“ nur dieser
    # Umsatz (Sammelkonto oder kein Konto)
    quelle: str = ""

    @property
    def sphaere_name(self) -> str:
        return dict(SPHAEREN).get(self.sphaere, "") if self.sphaere else ""

    @property
    def soll_haben(self) -> str:
        return "S" if self.betrag > 0 else "H"


@dataclass
class Ergebnis:
    von: dt.date
    bis: dt.date
    zeilen: list[Zeile]
    hinweise: list[str]

    @property
    def fehlerhafte(self) -> list[Zeile]:
        return [z for z in self.zeilen if z.fehlt]

    @property
    def summe_ein(self) -> Decimal:
        return sum((z.betrag for z in self.zeilen if z.betrag > 0), NULL)

    @property
    def summe_aus(self) -> Decimal:
        return sum((-z.betrag for z in self.zeilen if z.betrag < 0), NULL)


# --- Konten prüfen und vorschlagen ---


def konto_gueltig(wert: str, laenge: int) -> bool:
    return bool(re.fullmatch(r"\d{1,8}", wert)) and len(wert) <= laenge


def wj_beginn(tag: dt.date, monat: int) -> dt.date:
    """Erster Tag des Geschäftsjahres, in dem der Tag liegt."""
    jahr = tag.year if tag.month >= monat else tag.year - 1
    return dt.date(jahr, monat, 1)


def vorschlaege(e: DatevEinstellungen) -> dict[str, str]:
    """Die Vorschläge des Kontenrahmens in der Länge der Sachkonten: bei fünf Stellen wird aus
    1000 die 10000 (die abgesetzte letzte Ziffer gehört zur Nummer)."""
    return {k: wert.ljust(max(e.sachkontenlaenge, len(wert)), "0")
            for k, wert in VORSCHLAEGE.get(e.kontenrahmen, {}).items()}  # fmt: skip


def vorschlaege_eintragen(e: DatevEinstellungen | None = None) -> int:
    """Trägt in leere Felder die sicheren Vorschläge des gewählten Kontenrahmens ein: das erste
    Konto ohne Bank als Kasse (weitere fortlaufend), Bankkonten ab dem Bankkonto in Zehnerschritten,
    Geldtransit und das Sammelkonto. Vorhandenes bleibt. Gibt zurück, wie viele es waren."""
    e = e or DatevEinstellungen.laden()
    v = vorschlaege(e)
    faktor = 10 ** max(e.sachkontenlaenge - 4, 0)
    belegt = {k.datev_konto for k in Bankkonto.objects.exclude(datev_konto="")}
    anzahl = 0

    def frei(start: str, schritt: int) -> str:
        nummer = int(start)
        while str(nummer).zfill(len(start)) in belegt:
            nummer += schritt
        return str(nummer).zfill(len(start))

    for konto in Bankkonto.objects.filter(datev_konto="").order_by("pk"):
        start = v.get("kasse" if konto.ohne_bank else "bank")
        if not start:
            continue
        konto.datev_konto = frei(start, (1 if konto.ohne_bank else 10) * faktor)
        belegt.add(konto.datev_konto)
        konto.save(update_fields=["datev_konto"])
        anzahl += 1
    for feld, schluessel in (("konto_geldtransit", "geldtransit"),
                             ("konto_ungeklaert", "ungeklaert")):  # fmt: skip
        if not getattr(e, feld) and v.get(schluessel):
            setattr(e, feld, v[schluessel])
            anzahl += 1
    e.save()
    return anzahl


# --- Buchungen zusammenstellen ---


def _kategorie_angaben(k: Kategorie | None) -> tuple[str, str]:
    """DATEV-Konto und Sphäre einer Kategorie; was leer ist, kommt von der übergeordneten."""
    if k is None:
        return "", ""
    konto, sphaere = k.datev_konto, k.sphaere
    if k.ober_id:
        konto = konto or k.ober.datev_konto
        sphaere = sphaere or k.ober.sphaere
    return konto, sphaere


def _gegenkonto(u: Umsatz, e: DatevEinstellungen) -> tuple[str, str, list[str], str, str]:
    """Gegenkonto, Sphäre, was fehlt, warum und woher (``Zeile.quelle``) – in dieser Reihenfolge:
    Umbuchung, Spende, Kategorie, Sammelkonto."""
    if u.umbuchung or u.ausgleich:
        return (e.konto_geldtransit, "", [] if e.konto_geldtransit else ["Geldtransit"],
                "Umbuchung zwischen eigenen Konten → Geldtransit",
                "e:konto_geldtransit")  # fmt: skip
    if u.spende_id or u.stand == Umsatz.Stand.SPENDE or u.teile.all():
        if u.spende_id and u.spende.mitgliedsbeitrag:
            konto = e.konto_beitraege or e.konto_spenden
            grund = "Als Mitgliedsbeitrag übernommen → Gegenkonto für Mitgliedsbeiträge"
            return (konto, "ideell", [] if konto else ["Gegenkonto für Mitgliedsbeiträge"], grund,
                    "e:konto_beitraege" if e.konto_beitraege else "e:konto_spenden")  # fmt: skip
        if u.teile.all() and e.konto_dauerspenden:
            return (e.konto_dauerspenden, "ideell", [],
                    "Sammellastschrift der Spenden-Abos → Gegenkonto für Dauerspenden",
                    "e:konto_dauerspenden")  # fmt: skip
        return (e.konto_spenden, "ideell",
                [] if e.konto_spenden else ["Gegenkonto für Geldspenden"],
                "Als Spende übernommen → Gegenkonto für Geldspenden",
                "e:konto_spenden")  # fmt: skip
    return _nach_kategorie(u, u.kategorie, e)


def _nach_kategorie(u: Umsatz, k: Kategorie | None,
                    e: DatevEinstellungen) -> tuple[str, str, list[str], str, str]:  # fmt: skip
    """Gegenkonto aus einer Kategorie – der des Umsatzes oder eines Teils (ADR 0247)."""
    konto, sphaere = _kategorie_angaben(k)
    if konto:
        geerbt = k.ober_id and not k.datev_konto
        grund = f"Kategorie „{k}“" + (f" (Konto von „{k.ober.name}“)" if geerbt else "")
        quelle = f"k:{k.ober_id if geerbt else k.pk}"
        return konto, sphaere, [], grund, quelle
    if e.konto_ungeklaert:
        grund = (f"Kategorie „{k}“ hat kein DATEV-Konto" if k
                 else "Ohne Kategorie") + " → Gegenkonto, wenn nichts passt"  # fmt: skip
        return e.konto_ungeklaert, sphaere, [], grund, f"u:{u.pk}"
    fehlt = (f"DATEV-Konto der Kategorie „{k}“" if k
             else "Kategorie (oder ein Gegenkonto für Ungeklärtes)")  # fmt: skip
    return "", sphaere, [fehlt], "", f"u:{u.pk}"


def _kategorieteile(u: Umsatz, e: DatevEinstellungen, konto: str) -> list[Zeile] | None:
    """Ein nach Kategorien aufgeteilter Umsatz (ADR 0247): eine Buchung je Teil, Belegfeld
    ``U<pk>-<n>``. None, wenn er nicht aufgeteilt ist oder Umbuchung bzw. Spende vorgeht."""
    teile = list(u.kategorieteile.all())
    if not teile or u.umbuchung or u.ausgleich or u.spende_id or u.stand == Umsatz.Stand.SPENDE:
        return None
    zeilen = []
    for i, t in enumerate(teile, 1):
        if t.ist_spende:  # dieser Teil ist eine Spende (Nachtrag zu ADR 0247)
            gegen, sphaere, fehlt, grund, quelle = _spendenteil(t, e)
        else:
            gegen, sphaere, fehlt, grund, quelle = _nach_kategorie(u, t.kategorie, e)
        zeilen.append(Zeile(
            u.datum, t.betrag, konto, gegen, f"U{u.pk}-{i}", _text(u.name, u.zweck),
            e.kostenstelle(sphaere), "Kontoumsatz, aufgeteilt", u, fehlt,
            f"Aufgeteilt: {grund}" if grund else "", sphaere, quelle,
        ))  # fmt: skip
    if sum((z.betrag for z in zeilen), NULL) != u.betrag:
        return None  # passt nicht mehr: dann wie ein gewöhnlicher Umsatz
    return zeilen


def _spendenteil(t, e: DatevEinstellungen) -> tuple[str, str, list[str], str, str]:
    """Gegenkonto für einen Teil, der Spende ist – wie bei einer ganz übernommenen Spende."""
    if t.spende_id and t.spende.mitgliedsbeitrag:
        konto = e.konto_beitraege or e.konto_spenden
        return (konto, "ideell", [] if konto else ["Gegenkonto für Mitgliedsbeiträge"],
                "Teil als Mitgliedsbeitrag übernommen → Gegenkonto für Mitgliedsbeiträge",
                "e:konto_beitraege" if e.konto_beitraege else "e:konto_spenden")  # fmt: skip
    return (e.konto_spenden, "ideell", [] if e.konto_spenden else ["Gegenkonto für Geldspenden"],
            "Teil als Spende übernommen → Gegenkonto für Geldspenden",
            "e:konto_spenden")  # fmt: skip


def _text(*teile) -> str:
    text = " ".join(" ".join(str(t).split()) for t in teile if t)
    return text[:60]


def _abrechnung(u: Umsatz, e: DatevEinstellungen, konto: str) -> list[Zeile] | None:
    """Eine Kassenbuchung aus einer Abrechnung (ADR 0206) in ihre Einzelteile zerlegen. Gibt None
    zurück, wenn das nicht geht (Abrechnung weg, Summen stimmen nicht) – dann zählt die Buchung
    als gewöhnlicher Umsatz."""
    teile = u.schluessel.split("-")
    if len(teile) != 3 or not teile[1].isdigit():
        return None
    from apps.core import module

    if not module.aktiv("abrechnung"):
        return None
    from apps.abrechnung import ablauf
    from apps.abrechnung.models import Monatsabrechnung

    abr = Monatsabrechnung.objects.select_related("stelle").filter(pk=int(teile[1])).first()
    if abr is None:
        return None
    zeitraum = ablauf.zeitraum_kurz(abr)
    kost = e.kostenstelle(e.sphaere_abrechnung)
    zeilen = []
    if teile[2] == "ein":
        werte = ablauf.einnahmen(abr)
        for schluessel, name in ablauf.EINNAHMEN:
            if schluessel == "bar_gesamt" or not werte.get(schluessel):
                continue
            zeilen.append(Zeile(
                u.datum, Decimal(werte[schluessel]), konto, e.konto_abrechnung_ein,
                f"A{abr.pk}", _text(abr.stelle.name, zeitraum, name), kost,
                "Abrechnung, Einnahmen", u,
                [] if e.konto_abrechnung_ein else ["Einnahmen der Ausgabestellen"],
                f"Abrechnung: {name} → Einnahmen der Ausgabestellen", e.sphaere_abrechnung,
                "e:konto_abrechnung_ein",
            ))  # fmt: skip
    elif teile[2] == "aus":
        for p in abr.posten.order_by("datum", "pk"):
            gegen = e.art_konten.get(p.art) or e.konto_abrechnung_aus
            zeilen.append(Zeile(
                u.datum, -p.betrag, konto, gegen, f"A{abr.pk}-{p.pk}",
                _text(abr.stelle.name, f"{p.datum:%d.%m.}", p.art, p.empfaenger), kost,
                "Abrechnung, Ausgabe", u, [] if gegen else ["Ausgaben der Ausgabestellen"],
                f"Abrechnung: Ausgabe „{p.art}“ → " + (
                    "Konto dieser Art" if e.art_konten.get(p.art)
                    else "Ausgaben der Ausgabestellen"),
                e.sphaere_abrechnung, f"a:{p.art}",
            ))  # fmt: skip
    if sum((z.betrag for z in zeilen), NULL) != u.betrag:
        return None
    return zeilen


def _zeilen(u: Umsatz, e: DatevEinstellungen) -> list[Zeile]:
    """Die Buchung(en), die aus einem Umsatz in der Datei werden."""
    if not u.betrag:
        return []
    konto = u.konto.datev_konto if u.konto else ""
    fehlt_konto = [] if konto else [f"DATEV-Konto für „{u.konto or u.konto_name}“"]
    if konto and not konto_gueltig(konto, e.sachkontenlaenge):
        fehlt_konto = [f"DATEV-Konto „{konto}“ ist länger als die Sachkonten"]
    zeilen = _abrechnung(u, e, konto) if u.schluessel.startswith("abrechnung-") else None
    if zeilen is None:
        zeilen = _kategorieteile(u, e, konto)
    if zeilen is None:
        gegen, sphaere, fehlt, grund, quelle = _gegenkonto(u, e)
        zeilen = [Zeile(
            u.datum, u.betrag, konto, gegen, f"U{u.pk}", _text(u.name, u.zweck),
            e.kostenstelle(sphaere), "Kontoumsatz", u, fehlt, grund, sphaere, quelle,
        )]  # fmt: skip
    for z in zeilen:
        z.fehlt = fehlt_konto + z.fehlt
        if z.gegenkonto and not konto_gueltig(z.gegenkonto, e.sachkontenlaenge):
            z.fehlt.append(f"Gegenkonto „{z.gegenkonto}“ ist länger als die Sachkonten")
    return zeilen


def fuer_umsatz(u: Umsatz) -> list[Zeile]:
    """Wie ein einzelner Umsatz im DATEV-Export erscheint – für die Seite der Buchung."""
    return _zeilen(u, DatevEinstellungen.laden())


def zusammenstellen(von: dt.date, bis: dt.date) -> Ergebnis:
    """Alle Buchungen im Zeitraum, wie sie in die Datei kämen, mit dem, was jeweils fehlt."""
    if bis < von:
        raise DatevFehler("Das Ende liegt vor dem Anfang.")
    e = DatevEinstellungen.laden()
    if wj_beginn(von, e.wj_beginn) != wj_beginn(bis, e.wj_beginn):
        raise DatevFehler("Eine Datei umfasst höchstens ein Geschäftsjahr. Bitte den Zeitraum "
                          "teilen.")  # fmt: skip
    umsaetze = (Umsatz.objects.filter(datum__range=(von, bis))
                .select_related("konto", "kategorie__ober", "spende")
                .prefetch_related(Prefetch("teile"), "kategorieteile__kategorie__ober",
                                  "kategorieteile__spende")
                .order_by("datum", "pk"))  # fmt: skip
    zeilen, hinweise = [], []
    offen = 0
    for u in umsaetze:
        zeilen.extend(_zeilen(u, e))
        if u.betrag and u.stand == Umsatz.Stand.OFFEN and not u.umbuchung:
            offen += 1
    if offen:
        hinweise.append(f"{offen} Umsätze sind noch offen (vielleicht Spenden). Sie gehen auf das "
                        "Sammelkonto oder das Konto ihrer Kategorie.")  # fmt: skip
    hinweise.extend(_nicht_gebuchte_abrechnungen(von, bis))
    return Ergebnis(von, bis, zeilen, hinweise)


def _nicht_gebuchte_abrechnungen(von: dt.date, bis: dt.date) -> list[str]:
    """Bestätigte Abrechnungen im Zeitraum, die noch in keinem Konto ohne Bank gebucht sind."""
    from apps.bank import einnahmen

    liste = [v for v in einnahmen.vorschlaege()
             if v.abrechnung.monat <= bis and v.abrechnung.ende >= von.replace(day=1)]  # fmt: skip
    if not liste:
        return []
    namen = ", ".join(f"{v.abrechnung.stelle.name} {v.zeitraum}" for v in liste[:5])
    mehr = " …" if len(liste) > 5 else ""
    return [f"Noch nicht in einem Konto ohne Bank gebucht und deshalb nicht in der Datei: "
            f"{namen}{mehr}."]  # fmt: skip


# --- Datei schreiben ---


def _s(wert) -> str:
    """Text in Anführungszeichen; leer ohne."""
    if wert in (None, ""):
        return ""
    return '"' + str(wert).replace('"', '""') + '"'


def _betrag(wert: Decimal) -> str:
    return f"{abs(wert):.2f}".replace(".", ",")


def _beleg(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9$&%*+\-/]", "", text)[:36]


def kopf(e: DatevEinstellungen, von: dt.date, bis: dt.date, wer: str) -> list[str]:
    jetzt = timezone.localtime()
    return [
        _s("EXTF"), "700", "21", _s("Buchungsstapel"), "13",
        jetzt.strftime("%Y%m%d%H%M%S") + f"{jetzt.microsecond // 1000:03d}", "", "",
        _s(wer[:25]), "", str(e.berater), str(e.mandant),
        wj_beginn(von, e.wj_beginn).strftime("%Y%m%d"), str(e.sachkontenlaenge),
        von.strftime("%Y%m%d"), bis.strftime("%Y%m%d"),
        _s(f"bintafeln {von:%d.%m.%Y}-{bis:%d.%m.%Y}"[:30]), "", "1", "", "0", _s("EUR"),
        "", "", "", "", _s(e.kontenrahmen), "", "", "", "",
    ]  # fmt: skip


def _zeile(z: Zeile) -> list[str]:
    werte = [""] * SPALTEN
    werte[UMSATZ - 1] = _betrag(z.betrag)
    werte[SOLL_HABEN - 1] = _s("S" if z.betrag > 0 else "H")
    werte[WKZ - 1] = _s("EUR")
    werte[KONTO - 1] = str(int(z.konto))
    werte[GEGENKONTO - 1] = str(int(z.gegenkonto))
    werte[BELEGDATUM - 1] = z.datum.strftime("%d%m")
    werte[BELEGFELD1 - 1] = _s(_beleg(z.beleg))
    werte[BUCHUNGSTEXT - 1] = _s(z.text)
    werte[KOST1 - 1] = _s(z.kost1[:36])
    werte[FESTSCHREIBUNG - 1] = "0"
    return werte


SPALTENNAMEN = [
    "Umsatz (ohne Soll/Haben-Kz)", "Soll/Haben-Kennzeichen", "WKZ Umsatz", "Kurs", "Basisumsatz",
    "WKZ Basisumsatz", "Konto", "Gegenkonto (ohne BU-Schlüssel)", "BU-Schlüssel", "Belegdatum",
    "Belegfeld 1", "Belegfeld 2", "Skonto", "Buchungstext", "Postensperre",
    "Diverse Adressnummer", "Geschäftspartnerbank", "Sachverhalt", "Zinssperre", "Beleglink",
    *[f"Beleginfo – {t} {n}" for n in range(1, 9) for t in ("Art", "Inhalt")],
    "KOST1 – Kostenstelle", "KOST2 – Kostenstelle", "Kost Menge", "EU-Land u. USt-IdNr.",
    "EU-Steuersatz", "Abw. Versteuerungsart", "Sachverhalt L+L", "Funktionsergänzung L+L",
    "BU 49 Hauptfunktionstyp", "BU 49 Hauptfunktionsnummer", "BU 49 Funktionsergänzung",
    *[f"Zusatzinformation – {t} {n}" for n in range(1, 21) for t in ("Art", "Inhalt")],
    "Stück", "Gewicht", "Zahlweise", "Forderungsart", "Veranlagungsjahr",
    "Zugeordnete Fälligkeit", "Skontotyp", "Auftragsnummer", "Buchungstyp",
    "USt-Schlüssel (Anzahlungen)", "EU-Mitgliedstaat (Anzahlungen)",
    "Sachverhalt L+L (Anzahlungen)", "EU-Steuersatz (Anzahlungen)", "Erlöskonto (Anzahlungen)",
    "Herkunft-Kz", "Leerfeld", "KOST-Datum", "SEPA-Mandatsreferenz", "Skontosperre",
    "Gesellschaftername", "Beteiligtennummer", "Identifikationsnummer", "Zeichnernummer",
    "Postensperre bis", "Bezeichnung", "Kennzeichen", "Festschreibung", "Leistungsdatum",
    "Datum Zuord.", "Fälligkeit", "Generalumkehr", "Steuersatz", "Land", "Abrechnungsreferent",
    "BVV-Position", "EU-Mitgliedstaat u. UStID (Ursprung)", "EU-Steuersatz (Ursprung)",
    "Abw. Skontokonto",
]  # fmt: skip
assert len(SPALTENNAMEN) == SPALTEN


def bereit(e: DatevEinstellungen) -> list[str]:
    """Was noch fehlt, bevor eine Datei entstehen kann."""
    fehlt = []
    if not e.berater or not 1001 <= e.berater <= 9999999:
        fehlt.append("Beraternummer (1001 bis 9999999)")
    if not e.mandant or not 1 <= e.mandant <= 99999:
        fehlt.append("Mandantennummer (1 bis 99999)")
    if not 4 <= e.sachkontenlaenge <= 8:
        fehlt.append("Länge der Sachkonten (4 bis 8)")
    return fehlt


def datei(ergebnis: Ergebnis, wer: str) -> bytes:
    """Die Datei für das Steuerbüro: Semikolon, Zeilenende CRLF, Zeichensatz Windows-1252."""
    e = DatevEinstellungen.laden()
    fehlt = bereit(e)
    if fehlt:
        raise DatevFehler("Es fehlt noch: " + ", ".join(fehlt) + ".")
    if ergebnis.fehlerhafte:
        raise DatevFehler(f"Bei {len(ergebnis.fehlerhafte)} Buchung(en) fehlt noch ein Konto.")
    if not ergebnis.zeilen:
        raise DatevFehler("In diesem Zeitraum gibt es keine Buchungen.")
    zeilen = [kopf(e, ergebnis.von, ergebnis.bis, wer), SPALTENNAMEN]
    zeilen += [_zeile(z) for z in ergebnis.zeilen]
    text = "".join(";".join(z) + "\r\n" for z in zeilen)
    return text.encode("cp1252", errors="replace")


def dateiname(von: dt.date, bis: dt.date) -> str:
    return f"EXTF_Buchungsstapel_{von:%Y%m%d}_{bis:%Y%m%d}.csv"
