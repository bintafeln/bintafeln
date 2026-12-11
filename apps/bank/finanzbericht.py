"""Finanzbericht eines Jahres für die Jahreshauptversammlung (ADR 0263).

Zählt die Kontoumsätze eines Jahres zusammen – nur Summen je Kategorie, nie einzelne Buchungen,
Namen oder Personen. Unterkategorien zählen bei ihrer übergeordneten Kategorie mit und stehen auf
einer eigenen Folie einzeln. Umbuchungen zwischen eigenen Konten zählen nicht. Eingänge, die als
Spende übernommen wurden und keine Kategorie haben, stehen als „Spenden“.
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from django.db.models import Q, Sum
from django.utils import timezone

from apps.bank import aufteilen, kategorien, konten
from apps.bank.models import FinanzberichtEinstellungen, Kategorie, Umsatz

NULL = Decimal("0.00")
SPENDEN = "Spenden"
OHNE_EIN = "Nicht zugeordnete Einnahmen"
OHNE_AUS = "Nicht zugeordnete Ausgaben"
SONSTIGES = "Sonstiges"
HOECHSTENS = 8  # so viele Balken je Folie, der Rest wird „Sonstiges“
FOLIEN = FinanzberichtEinstellungen.FOLIEN


@dataclass
class Posten:
    name: str
    betrag: Decimal  # immer positiv: Einnahme oder Ausgabe
    teile: list["Posten"] = field(default_factory=list)  # Unterkategorien
    anteil: int = 0  # Breite des Balkens in Prozent des größten Postens
    pk: int | None = None  # die (übergeordnete) Kategorie, sonst leer

    @property
    def mit_teilen(self) -> bool:
        return len(self.teile) > 1


@dataclass
class Kontostand:
    name: str
    anfang: Decimal | None
    ende: Decimal | None


@dataclass
class Jahr:
    einnahmen: list[Posten]
    ausgaben: list[Posten]

    @property
    def summe_ein(self) -> Decimal:
        return sum((p.betrag for p in self.einnahmen), NULL)

    @property
    def summe_aus(self) -> Decimal:
        return sum((p.betrag for p in self.ausgaben), NULL)

    @property
    def ergebnis(self) -> Decimal:
        return self.summe_ein - self.summe_aus


def aufrunden(betrag: Decimal, aufschlag: Decimal, runden: int) -> Decimal:
    """Betrag plus ``aufschlag`` Prozent, aufgerundet auf ein Vielfaches von ``runden`` Euro."""
    if betrag <= 0:
        return NULL
    wert = betrag * (1 + aufschlag / 100)
    stufe = Decimal(max(runden, 1))
    return (wert / stufe).to_integral_value(rounding=ROUND_CEILING) * stufe


def betrag_lesen(text) -> Decimal | None:
    """Ein von Hand eingetragener Planbetrag („1.200“, „1200,50“); leer oder unlesbar → None."""
    text = str(text or "").strip().replace("€", "").replace(" ", "")
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") == 1 and len(text.split(".")[1]) == 3:
        text = text.replace(".", "")  # „1.200“ = tausendzweihundert
    try:
        wert = Decimal(text)
    except InvalidOperation:
        return None
    return wert if wert >= 0 else None


@dataclass
class Planzeile:
    art: str  # "ein" oder "aus"
    name: str
    ist: Decimal  # Betrag im Berichtsjahr
    berechnet: Decimal  # mit Aufschlag, aufgerundet
    von_hand: Decimal | None = None

    @property
    def schluessel(self) -> str:
        return f"{self.art}:{self.name}"

    @property
    def plan(self) -> Decimal:
        return self.berechnet if self.von_hand is None else self.von_hand


@dataclass
class Budget:
    """Ausblick: Plan fürs nächste Jahr aus den Beträgen des Berichtsjahres (ADR 0263, Nachtrag)."""

    jahr: int  # das geplante Jahr
    einnahmen: list[Planzeile]
    ausgaben: list[Planzeile]
    aufschlag: Decimal
    runden: int
    nur_ausgaben: bool

    @property
    def zeilen(self) -> list[Planzeile]:
        return self.einnahmen + self.ausgaben

    @property
    def ist_ein(self) -> Decimal:
        return sum((z.ist for z in self.einnahmen), NULL)

    @property
    def ist_aus(self) -> Decimal:
        return sum((z.ist for z in self.ausgaben), NULL)

    @property
    def plan_ein(self) -> Decimal:
        return sum((z.plan for z in self.einnahmen), NULL)

    @property
    def plan_aus(self) -> Decimal:
        return sum((z.plan for z in self.ausgaben), NULL)

    @property
    def ist_ergebnis(self) -> Decimal:
        return self.ist_ein - self.ist_aus

    @property
    def plan_ergebnis(self) -> Decimal:
        return self.plan_ein - self.plan_aus

    @property
    def erklaerung(self) -> str:
        return _budget_erklaerung(self)


def budget(jahr: int, einnahmen: list["Posten"], ausgaben: list["Posten"],
           e: FinanzberichtEinstellungen) -> Budget:  # fmt: skip
    """Je Posten: Betrag + Aufschlag, aufgerundet; von Hand eingetragene Beträge gehen vor.
    Mit „nur Ausgaben“ werden die Einnahmen ohne Aufschlag geplant (nur aufgerundet)."""
    von_hand = e.budget_von_hand or {}

    def zeilen(posten, art):
        prozent = Decimal(0) if art == "ein" and e.budget_nur_ausgaben else e.budget_aufschlag
        liste = []
        for p in posten:
            z = Planzeile(art, p.name, p.betrag, aufrunden(p.betrag, prozent, e.budget_runden))
            z.von_hand = betrag_lesen(von_hand.get(z.schluessel))
            liste.append(z)
        return liste

    return Budget(jahr + 1, zeilen(einnahmen, "ein"), zeilen(ausgaben, "aus"),
                  e.budget_aufschlag, e.budget_runden, e.budget_nur_ausgaben)  # fmt: skip


@dataclass
class Bericht:
    jahr: int
    bis: dt.date  # letzter gezählter Tag (31.12. oder heute im laufenden Jahr)
    werte: Jahr
    vorjahr: Jahr
    konten: list[Kontostand]
    folien: set[str] = field(default_factory=lambda: {k for k, _ in FOLIEN})
    ohne_folie: set[int] = field(default_factory=set)
    texte: dict[str, str] = field(default_factory=dict)
    budget: Budget | None = None

    @property
    def zeigen(self) -> dict[str, bool]:
        """Je Folie, ob sie gezeigt wird – für die Vorlage."""
        return {k: k in self.folien for k, _ in FOLIEN}

    @property
    def laufend(self) -> bool:
        return self.bis.year == self.jahr and self.bis < dt.date(self.jahr, 12, 31)

    @property
    def einnahmen(self) -> list[Posten]:
        return _kuerzen(self.werte.einnahmen)

    @property
    def ausgaben(self) -> list[Posten]:
        return _kuerzen(self.werte.ausgaben)

    @property
    def paare(self) -> list[tuple[Posten | None, Posten | None]]:
        """Einnahmen und Ausgaben nebeneinander, wie auf den Folien (für die Übersicht)."""
        from itertools import zip_longest

        return list(zip_longest(self.einnahmen, self.ausgaben))

    @property
    def seiten(self) -> list[tuple[str, list[Posten], str]]:
        """Die Folien mit allen Einnahmen und allen Ausgaben: (Titel, Posten, Art)."""
        return [("Einnahmen", self.einnahmen, "ein"), ("Ausgaben", self.ausgaben, "aus")]

    @property
    def einzeln(self) -> list[tuple[str, Posten]]:
        """Posten mit Unterkategorien für je eine eigene Folie: („Einnahmen“/„Ausgaben“, Posten)."""

        def eigene(p):
            return p.mit_teilen and p.name != SONSTIGES and p.pk not in self.ohne_folie

        ein = [("Einnahmen", p) for p in self.werte.einnahmen if eigene(p)]
        aus = [("Ausgaben", p) for p in self.werte.ausgaben if eigene(p)]
        for _, p in ein + aus:
            _breiten(p.teile)
        return ein + aus

    @property
    def ueberblick(self) -> list[Posten]:
        return _breiten([Posten("Einnahmen", self.werte.summe_ein),
                         Posten("Ausgaben", self.werte.summe_aus)])  # fmt: skip

    @property
    def vergleich(self) -> list[tuple[str, Decimal, Decimal]]:
        """(Bezeichnung, Vorjahr, Jahr) für Einnahmen, Ausgaben und Ergebnis."""
        v, w = self.vorjahr, self.werte
        return [("Einnahmen", v.summe_ein, w.summe_ein), ("Ausgaben", v.summe_aus, w.summe_aus),
                ("Ergebnis", v.ergebnis, w.ergebnis)]  # fmt: skip

    @property
    def vergleich_balken(self) -> list[tuple[str, list[Posten]]]:
        """Einnahmen und Ausgaben beider Jahre als Balken mit gemeinsamem Maßstab."""
        p = _breiten([Posten(str(self.jahr - 1), self.vorjahr.summe_ein),
                      Posten(str(self.jahr), self.werte.summe_ein),
                      Posten(str(self.jahr - 1), self.vorjahr.summe_aus),
                      Posten(str(self.jahr), self.werte.summe_aus)])  # fmt: skip
        return [("Einnahmen", p[:2]), ("Ausgaben", p[2:])]

    @property
    def summe_anfang(self) -> Decimal | None:
        werte = [k.anfang for k in self.konten if k.anfang is not None]
        return sum(werte, NULL) if werte else None

    @property
    def summe_ende(self) -> Decimal | None:
        werte = [k.ende for k in self.konten if k.ende is not None]
        return sum(werte, NULL) if werte else None

    @property
    def leer(self) -> bool:
        return not self.werte.einnahmen and not self.werte.ausgaben

    @property
    def mit_vorjahr(self) -> bool:
        return bool(self.vorjahr.einnahmen or self.vorjahr.ausgaben)


def _breiten(posten: list[Posten]) -> list[Posten]:
    groesster = max((p.betrag for p in posten), default=NULL)
    for p in posten:
        p.anteil = int(p.betrag * 100 / groesster) if groesster else 0
        p.anteil = max(p.anteil, 1) if p.betrag else 0
        if p.teile:
            _breiten(p.teile)
    return posten


def _kopie(p: Posten) -> Posten:
    return Posten(p.name, p.betrag, [Posten(t.name, t.betrag) for t in p.teile], pk=p.pk)


def _sonstiges(posten: list[Posten]) -> Posten:
    """Mehrere Posten als einer: „Sonstiges“ mit ihnen als Teilen (ein „Sonstiges“ darunter
    wird aufgelöst)."""
    teile = []
    for p in posten:
        teile += p.teile if p.name == SONSTIGES else [Posten(p.name, p.betrag)]
    return Posten(SONSTIGES, sum((p.betrag for p in posten), NULL), teile)


def _ordnen(posten: list[Posten]) -> list[Posten]:
    """Größte zuerst; „Sonstiges“ und nicht Zugeordnetes ans Ende."""
    return sorted(posten, key=lambda p: (p.name in (OHNE_EIN, OHNE_AUS), p.name == SONSTIGES,
                                         -p.betrag))  # fmt: skip


def _kuerzen(posten: list[Posten]) -> list[Posten]:
    """Höchstens ``HOECHSTENS`` Balken: die kleinsten zusammen als „Sonstiges“."""
    posten = [_kopie(p) for p in posten]
    if len(posten) <= HOECHSTENS:
        return _breiten(posten)
    normal = [p for p in posten if p.name != SONSTIGES]
    rest = normal[HOECHSTENS - 1 :] + [p for p in posten if p.name == SONSTIGES]
    return _breiten(normal[: HOECHSTENS - 1] + [_sonstiges(rest)])


def zusammenfassen(posten: list[Posten], pks: set[int]) -> list[Posten]:
    """Die Posten der Kategorien ``pks`` nur als „Sonstiges“."""
    weg = [p for p in posten if p.pk in pks]
    if not weg:
        return posten
    bleiben = [p for p in posten if p.pk not in pks and p.name != SONSTIGES]
    weg += [p for p in posten if p.name == SONSTIGES]
    return _ordnen(bleiben + [_sonstiges(weg)])


def _spenden_q() -> Q:
    return Q(kategorie__isnull=True, kategorieteile__isnull=True) & (
        Q(stand=Umsatz.Stand.SPENDE) | Q(spende__isnull=False) | Q(teile__isnull=False)
    )


def jahr_rechnen(von: dt.date, bis: dt.date, ohne: set[int] = frozenset()) -> Jahr:
    """Einnahmen und Ausgaben im Zeitraum; Kategorien in ``ohne`` (und ihre Unterkategorien)
    zählen nicht mit."""
    umsaetze = Umsatz.objects.filter(datum__gte=von, datum__lte=bis, umbuchung=False)
    spenden = umsaetze.filter(_spenden_q()).distinct()
    spenden_summe = Umsatz.objects.filter(pk__in=spenden.values("pk")).aggregate(s=Sum("betrag"))[
        "s"
    ]
    # dazu, was in aufgeteilten Umsätzen als Teil Spende ist (ADR 0247, Nachtrag)
    spenden_summe = (spenden_summe or NULL) + aufteilen.spenden_summe(umsaetze)
    gruppen: dict[int, dict[str, Decimal]] = {}  # Kategorie → {Name des Teils: Saldo}
    namen: dict[int, str] = {}
    ohne_ein = ohne_aus = NULL
    alle = {k.pk: k for k in Kategorie.objects.select_related("ober")}
    for z in kategorien.summen(umsaetze.exclude(pk__in=spenden.values("pk")), spendenteile=False):
        k = alle.get(z["pk"])
        if k is None:
            ohne_ein += z["ein"]
            ohne_aus -= z["aus"]
            continue
        oben = k.ober or k
        if k.pk in ohne or oben.pk in ohne:
            continue
        teile = gruppen.setdefault(oben.pk, {})
        teile[k.name] = teile.get(k.name, NULL) + z["summe"]
        namen[oben.pk] = oben.name
    ein, aus = [], []
    for pk, teile in gruppen.items():
        saldo = sum(teile.values(), NULL)
        if not saldo:
            continue
        richtung = 1 if saldo > 0 else -1
        unter = [Posten(n, b * richtung) for n, b in teile.items() if b * richtung > 0]
        posten = Posten(namen[pk], abs(saldo), sorted(unter, key=lambda p: -p.betrag), pk=pk)
        (ein if saldo > 0 else aus).append(posten)
    if spenden_summe and spenden_summe > 0:
        bisher = next((p for p in ein if p.name == SPENDEN), None)
        if bisher:
            bisher.betrag += spenden_summe
            bisher.teile.append(Posten("ohne Kategorie", spenden_summe))
        else:
            ein.append(Posten(SPENDEN, spenden_summe))
    if ohne_ein:
        ein.append(Posten(OHNE_EIN, ohne_ein))
    if ohne_aus:
        aus.append(Posten(OHNE_AUS, ohne_aus))
    return Jahr(_ordnen(ein), _ordnen(aus))


def bericht(jahr: int, heute: dt.date | None = None,
            einstellungen: FinanzberichtEinstellungen | None = None) -> Bericht:  # fmt: skip
    """Der Bericht eines Jahres, wie in ``einstellungen`` (Vorgabe: die gespeicherten)
    vorbereitet."""
    e = einstellungen or FinanzberichtEinstellungen.laden()
    heute = heute or timezone.localdate()
    bis = min(dt.date(jahr, 12, 31), heute)
    anfang = dt.date(jahr - 1, 12, 31)
    aus_konten = set(e.konten_aus.values_list("pk", flat=True))
    staende = [Kontostand(str(k), konten.stand_am(k, anfang), konten.stand_am(k, bis))
               for k in konten.geordnet() if k.pk not in aus_konten]  # fmt: skip
    sonstiges = set(e.zu_sonstiges.values_list("pk", flat=True))
    ohne = set(e.ausgeblendet.values_list("pk", flat=True))
    werte = jahr_rechnen(dt.date(jahr, 1, 1), bis, ohne)
    werte = Jahr(zusammenfassen(werte.einnahmen, sonstiges),
                 zusammenfassen(werte.ausgaben, sonstiges))  # fmt: skip
    # Geplant wird mit denselben Posten wie auf den Folien „Einnahmen“ und „Ausgaben“
    plan = budget(jahr, _kuerzen(werte.einnahmen), _kuerzen(werte.ausgaben), e)
    return Bericht(
        jahr=jahr,
        bis=bis,
        werte=werte,
        vorjahr=jahr_rechnen(dt.date(jahr - 1, 1, 1), dt.date(jahr - 1, 12, 31), ohne),
        konten=[s for s in staende if s.anfang is not None or s.ende is not None],
        folien=e.folien,
        ohne_folie=set(e.ohne_folie.values_list("pk", flat=True)),
        texte={
            "untertitel": e.untertitel,
            "anmerkung": e.anmerkung,
            "dank_titel": e.dank_titel,
            "dank_text": e.dank_text,
        },  # fmt: skip
        budget=plan,
    )


def jahre(heute: dt.date | None = None) -> list[int]:
    """Jahre mit Kontoumsätzen, das jüngste zuerst; mindestens das laufende."""
    heute = heute or timezone.localdate()
    mit = {d.year for d in Umsatz.objects.dates("datum", "year")}
    return sorted(mit | {heute.year}, reverse=True)


def vorgabe_jahr(heute: dt.date | None = None) -> int:
    """Für die Versammlung zählt meist das abgeschlossene Vorjahr."""
    heute = heute or timezone.localdate()
    return heute.year - 1


# --- PDF: eine Seite je Folie, im Querformat ---------------------------------------------------

EIN_FARBE, AUS_FARBE = "#1baf7a", "#eb6834"


def _balken(anteil: int, farbe: str, breite: float):
    from reportlab.graphics.shapes import Drawing, Rect
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    zeichnung = Drawing(breite, 5 * mm)
    if anteil:
        zeichnung.add(Rect(0, 0.5 * mm, breite * anteil / 100, 4 * mm, strokeColor=None,
                           fillColor=colors.HexColor(farbe)))  # fmt: skip
    return zeichnung


def _euro(betrag: Decimal, stellen: int = 0) -> str:
    text = f"{betrag:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} €"


def _balken_tabelle(pdf, posten: list[Posten], farbe: str) -> None:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm

    breite = landscape(A4)[0] - 40 * mm
    if not posten:
        return pdf.absatz("Keine.")
    zeilen = [[p.name, _balken(p.anteil, farbe, 0.5 * breite - 4 * mm), _euro(p.betrag)]
              for p in posten]  # fmt: skip
    pdf.tabelle(["", "", "Betrag"], zeilen, breiten=[0.33, 0.5, 0.17], rechts=(2,))


def pdf(b: Bericht) -> bytes:
    """Der Bericht als PDF: dieselben Folien wie die Präsentation, je eine Seite."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import PageBreak

    from apps.core.pdf import Pdf

    unter = b.texte.get("untertitel", "")
    if b.laufend:
        unter = f"{unter} – Stand {b.bis:%d.%m.%Y}".strip(" –")
    dok = Pdf(f"Finanzbericht {b.jahr}", unter, landscape(A4))

    seiten = []

    def neue_seite(titel):
        if seiten:
            dok.element(PageBreak())
        seiten.append(titel)
        dok.ueberschrift(titel)

    if b.leer:
        dok.absatz(f"Für {b.jahr} sind keine Kontoumsätze gespeichert.")
        return dok.erzeugen()
    if b.zeigen["ueberblick"]:
        neue_seite(f"Das Jahr {b.jahr} im Überblick")
        ein, aus = b.ueberblick
        _balken_tabelle(dok, [ein], EIN_FARBE)
        _balken_tabelle(dok, [aus], AUS_FARBE)
        dok.abstand()
        wie = "mehr eingenommen als ausgegeben" if b.werte.ergebnis >= 0 else (
            "mehr ausgegeben als eingenommen")  # fmt: skip
        vorzeichen = "+" if b.werte.ergebnis > 0 else ""
        dok.absatz(f"Ergebnis: {vorzeichen}{_euro(b.werte.ergebnis)} – {wie}")
        if b.texte.get("anmerkung"):
            dok.absatz(b.texte["anmerkung"])
    if b.konten and b.zeigen["konten"]:
        neue_seite("Kontostände")
        zeilen = [[k.name, "–" if k.anfang is None else _euro(k.anfang, 2),
                   "–" if k.ende is None else _euro(k.ende, 2)] for k in b.konten]  # fmt: skip
        if len(b.konten) > 1:
            zeilen.append(["Zusammen",
                           "–" if b.summe_anfang is None else _euro(b.summe_anfang, 2),
                           "–" if b.summe_ende is None else _euro(b.summe_ende, 2)])  # fmt: skip
        dok.tabelle(["Konto", f"31.12.{b.jahr - 1}", f"{b.bis:%d.%m.%Y}"], zeilen,
                    breiten=[0.5, 0.25, 0.25], rechts=(1, 2), summe=len(b.konten) > 1)  # fmt: skip
    for titel, liste, art in b.seiten:
        if b.zeigen["einnahmen" if art == "ein" else "ausgaben"]:
            neue_seite(f"{titel} {b.jahr}")
            _balken_tabelle(dok, liste, EIN_FARBE if art == "ein" else AUS_FARBE)
    if b.zeigen["einzeln"]:
        for richtung, p in b.einzeln:
            neue_seite(f"{richtung}: {p.name} – {_euro(p.betrag)}")
            _balken_tabelle(dok, p.teile, EIN_FARBE if richtung == "Einnahmen" else AUS_FARBE)
    if b.mit_vorjahr and b.zeigen["vergleich"]:
        neue_seite(f"Vergleich mit {b.jahr - 1}")
        dok.tabelle(["", str(b.jahr - 1), str(b.jahr)],
                    [[n, _euro(v), _euro(j)] for n, v, j in b.vergleich],
                    breiten=[0.4, 0.3, 0.3], rechts=(1, 2))  # fmt: skip
    if b.budget and b.zeigen["budget"]:
        plan = b.budget
        neue_seite(f"Ausblick: Budget {plan.jahr}")
        for titel, zeilen, ist, soll in (
            ("Einnahmen", plan.einnahmen, plan.ist_ein, plan.plan_ein),
            ("Ausgaben", plan.ausgaben, plan.ist_aus, plan.plan_aus),
        ):
            reihen = [[z.name, _euro(z.ist), _euro(z.plan)] for z in zeilen]
            reihen.append(["Zusammen", _euro(ist), _euro(soll)])
            dok.tabelle(
                [titel, str(b.jahr), f"Plan {plan.jahr}"],
                reihen,
                breiten=[0.5, 0.25, 0.25],
                rechts=(1, 2),
                summe=True,
            )
            dok.abstand()
        dok.tabelle(["", str(b.jahr), f"Plan {plan.jahr}"],
                    [["Ergebnis", _euro(plan.ist_ergebnis), _euro(plan.plan_ergebnis)]],
                    breiten=[0.5, 0.25, 0.25], rechts=(1, 2))  # fmt: skip
        dok.absatz(_budget_erklaerung(plan), klein=True)
    return dok.erzeugen()


def _budget_erklaerung(plan: Budget) -> str:
    """Wie die Planbeträge entstanden sind – steht unter der Folie und im PDF."""
    stufe = dict(FinanzberichtEinstellungen.RUNDEN).get(plan.runden, f"auf {plan.runden} €")
    prozent = f"{plan.aufschlag.normalize():f}".replace(".", ",")
    wo = "die Ausgaben" if plan.nur_ausgaben else "alle Beträge"
    satz = f"Plan: {wo} dieses Jahres plus {prozent} %, aufgerundet {stufe}."
    if any(z.von_hand is not None for z in plan.zeilen):
        satz += " Einzelne Beträge wurden von Hand festgelegt."
    return satz
