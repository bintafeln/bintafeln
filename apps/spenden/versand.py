"""Zuwendungsbestätigung zu einer Spende erstellen und verschicken – ein Vorgang auf der Seite der
Spende (ADR 0236): zusammenstellen (Weg, Dankesbrief), Vorschau genau dessen, was der Spender
bekommt, dann per E-Mail senden, zum Drucken ausstellen oder abbrechen.

Die Vorschau stellt die Bestätigung nur zum Schein aus: in einer Transaktion, die danach
zurückgerollt wird, und ohne unterschriebene Ausfertigung zu speichern. Abbrechen lässt deshalb
nichts zurück. Erst „Senden“ oder „Drucken“ stellt wirklich aus (fortlaufende Nummer). Die Regeln,
welche Spenden auf eine Bestätigung kommen, bleiben in ``bestaetigung.py``.
"""

import base64
import io
import re
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone
from django.utils.html import escape
from pypdf import PdfReader, PdfWriter

from apps.core import mail
from apps.core.models import TafelEinstellungen
from apps.serienbriefe import gestaltung
from apps.serienbriefe.brief import briefe_pdf
from apps.serienbriefe.models import SPENDENDANK, SPENDENDANK_SACH, Vorlage
from apps.spenden import bestaetigung as bst
from apps.spenden import dank as danken
from apps.spenden.models import Spende, SpendenEinstellungen, Zuwendungsbestaetigung

EMAIL, BRIEF = "email", "brief"
SKALA = 1.5  # Vorschaubilder: A4 ≈ 890 Pixel breit, im Browser kleiner gezeigt und lesbar


@dataclass
class Plan:
    """Was der Vorgang für diese Spende tun würde."""

    spende: Spende
    bestaetigung: Zuwendungsbestaetigung | None = None  # schon ausgestellt
    spenden: list = field(default_factory=list)  # kommen auf die Bestätigung
    hindernis: str = ""
    anschrift_fehlt: bool = False  # Hindernis ist die fehlende Anschrift
    nur: frozenset | None = None  # von Hand ausgewählte Spenden statt aller offenen des Jahres

    @property
    def nur_wert(self) -> str:
        """Die Auswahl für Adressen und versteckte Felder („3,7“), leer ohne Auswahl."""
        return ",".join(str(pk) for pk in sorted(self.nur)) if self.nur else ""

    @property
    def adresse(self):
        return self.spende.adresse

    @property
    def jahr(self) -> int:
        return self.spende.datum.year

    @property
    def summe(self):
        return sum(s.betrag or 0 for s in self.spenden)

    @property
    def sammel(self) -> bool:
        return len(self.spenden) > 1


class VersandFehler(ValueError):
    pass


def nur_lesen(wert: str | None) -> frozenset | None:
    """Die von Hand getroffene Auswahl aus der Adresse („3,7“) – ``None`` ohne brauchbare."""
    pks = frozenset(int(t) for t in (wert or "").split(",") if t.isdigit())
    return pks or None


def planen(spende: Spende, nur: frozenset | None = None) -> Plan:
    """Welche Bestätigung zu dieser Spende gehört – vorhanden oder neu – oder warum keine.
    ``nur``: statt aller offenen Geldspenden des Jahres nur diese (auf der Adressseite angehakt);
    die Spende selbst gehört immer dazu."""
    p = Plan(spende)
    if spende.bestaetigt:
        p.bestaetigung = spende.bestaetigung
        p.spenden = list(p.bestaetigung.spenden.order_by("datum", "pk"))
        return p
    if spende.anderswo_verschickt:
        p.hindernis = ("Die Bescheinigung für diese Spende ist schon auf anderem Weg verschickt; "
                       "bintafeln stellt dafür keine zweite aus.")  # fmt: skip
        return p
    if spende.ohne_bescheinigung:
        p.hindernis = bst.OHNE_BESCHEINIGUNG
        return p
    if not spende.adresse.anschrift_vollstaendig:
        p.hindernis = bst.ANSCHRIFT_FEHLT.format(name=spende.adresse.name or "den Spender")
        p.anschrift_fehlt = True
        return p
    fehlt = SpendenEinstellungen.laden().fehlende_angaben()
    if fehlt:
        p.hindernis = ("Für Zuwendungsbestätigungen fehlen noch Angaben unter „Finanzen → "
                       "Einstellungen → Spenden und Zuwendungsbestätigungen“: "
                       + ", ".join(fehlt) + ".")  # fmt: skip
        return p
    if spende.art == Spende.Art.SACH:
        if not spende.betrag:
            p.hindernis = "Ohne Wert der Sachspende ist keine Bestätigung möglich."
        p.spenden = [spende]
        return p
    offen = list(bst.offene_geldspenden(spende.adresse, p.jahr).order_by("datum", "pk"))
    if spende not in offen:
        p.hindernis = ("Für diese Spende stellt bintafeln keine Bestätigung aus (z. B. ein nicht "
                       "abziehbarer Mitgliedsbeitrag oder ohne Betrag).")  # fmt: skip
    if nur is not None:
        gewaehlt = [s for s in offen if s.pk in nur or s.pk == spende.pk]
        if len(gewaehlt) < len(offen):  # sonst ist es ohnehin alles
            p.nur, offen = frozenset(s.pk for s in gewaehlt), gewaehlt
    p.spenden = offen
    return p


def fuer_adresse(adresse) -> list[dict]:
    """Was sich für diesen Spender gleich erledigen lässt (Knöpfe auf der Adressseite): je Jahr
    die Bestätigung über alle offenen Geldspenden (mehrere = Sammelbestätigung), dazu schon
    ausgestellte, aber noch nicht verschickte Bestätigungen. ``spende`` ist die Spende, über die
    der Vorgang (`planen()`) geöffnet wird. Ohne vollständige Anschrift gibt es nichts Neues."""
    erg = []
    if adresse.anschrift_vollstaendig:
        jahre = adresse.spenden.filter(art=Spende.Art.GELD).values_list("datum__year", flat=True)
        for jahr in sorted(set(jahre), reverse=True):
            offen = list(bst.offene_geldspenden(adresse, jahr).order_by("datum", "pk"))
            if offen:
                summe = sum(s.betrag or 0 for s in offen)
                erg.append({"jahr": jahr, "spende": offen[0], "anzahl": len(offen),
                            "summe": summe, "nummer": None,
                            "pks": [s.pk for s in offen]})  # fmt: skip
    fertig = (Zuwendungsbestaetigung.objects
              .filter(spenden__adresse=adresse, storniert_am__isnull=True, versandt_am__isnull=True)
              .distinct().order_by("-nummer"))  # fmt: skip
    for b in fertig:
        spenden = list(b.spenden.order_by("datum", "pk"))
        erg.append({"jahr": spenden[0].datum.year, "spende": spenden[0], "anzahl": len(spenden),
                    "summe": sum(s.betrag or 0 for s in spenden), "nummer": b.nummer})  # fmt: skip
    return erg


def vorlagen():
    return Vorlage.objects.order_by("name")


def standard_vorlage(spende: Spende | None = None):
    """Die Vorlage für den Dankesbrief: bei einer Sachspende die mit der Verwendung „Dank für eine
    Sachspende“, sonst (und wenn es die nicht gibt) die für eine Geldspende; sonst keine."""
    if spende is not None and spende.art == Spende.Art.SACH:
        sach = Vorlage.objects.filter(verwendung=SPENDENDANK_SACH).first()
        if sach is not None:
            return sach
    return Vorlage.objects.filter(verwendung=SPENDENDANK).first()


def mail_moeglich(p: Plan) -> bool:
    return bool(p.adresse.email) and mail.eingerichtet()


def _ausstellen(p: Plan, von: str, benutzer, ausfertigen: bool) -> Zuwendungsbestaetigung:
    if p.bestaetigung is not None:
        return p.bestaetigung
    if p.hindernis:
        raise VersandFehler(p.hindernis)
    try:
        if p.spende.art == Spende.Art.SACH:
            return bst.sach_ausstellen(p.spende, von, benutzer, ausfertigen=ausfertigen)
        return bst.geld_ausstellen(p.adresse, p.jahr, von, benutzer, ausfertigen=ausfertigen,
                                   nur=p.nur)  # fmt: skip
    except bst.BestaetigungsFehler as grund:
        raise VersandFehler(str(grund)) from grund


# --- Was verschickt wird ------------------------------------------------------------------------


def _dank(p: Plan, b: Zuwendungsbestaetigung) -> danken.Dank:
    anzahl = Spende.objects.filter(adresse=p.adresse, datum__year=p.jahr).count()
    spenden = list(b.spenden.order_by("datum", "pk")) or p.spenden
    return danken.Dank(p.adresse, spenden=spenden, anzahl_im_jahr=anzahl, bestaetigungen=[b])


def _werte(p: Plan, b):
    from apps.serienbriefe import empfaenger as emp

    return danken.werte(_dank(p, b), p.jahr), emp.allgemein(p.jahr)


def dankesbrief(p: Plan, b, vorlage) -> bytes:
    e, allgemein = _werte(p, b)
    return briefe_pdf([(e.anschrift, *gestaltung.brief(vorlage, e, allgemein))], vorlage)


def dateiname(b: Zuwendungsbestaetigung) -> str:
    return f"Zuwendungsbestaetigung-{b.nummer}.pdf"


def entwurf(p: Plan, b, vorlage) -> tuple[str, str]:
    """(Betreff, Text als HTML) der Mail, wie sie in der Vorschau zum Ändern steht: der
    Dankesbrief mit eingesetzten Angaben, ohne Vorlage ein kurzer Begleittext."""
    if vorlage is not None:
        e, allgemein = _werte(p, b)
        return gestaltung.brief(vorlage, e, allgemein)
    tafel = TafelEinstellungen.laden()
    text = ("Guten Tag,\n\nanbei erhalten Sie Ihre Zuwendungsbestätigung. Herzlichen Dank für "
            "Ihre Unterstützung!\n\nMit freundlichen Grüßen\n" + (tafel.name or ""))  # fmt: skip
    absaetze = "".join(f"<p>{escape(a).replace(chr(10), '<br>')}</p>"
                       for a in text.split("\n\n"))  # fmt: skip
    return "Ihre Zuwendungsbestätigung", absaetze


def mail_inhalt(p: Plan, b, vorlage, betreff=None, html=None) -> tuple[str, str, str, list]:
    """(Betreff, Klartext, HTML, Bilder) der Mail: der Dankesbrief schön gestaltet als Text der
    Mail (Logo, Farbe der Tafel, Fußzeile der Vorlage). ``betreff``/``html``: in der Vorschau
    geänderter Text; leer = wie aus der Vorlage."""
    vorgabe_betreff, vorgabe_html = entwurf(p, b, vorlage)
    betreff = " ".join((betreff or "").split()) or vorgabe_betreff
    html = gestaltung.speichern(html) if html and html.strip() else vorgabe_html
    if vorlage is not None:
        return (betreff, *gestaltung.mail_fertig(vorlage, html))
    logo = gestaltung.mail_logo()
    return betreff, gestaltung.mail_text(html), gestaltung.mail_html(html, logo=bool(logo)), logo


def zusammen(teile: list[bytes]) -> bytes:
    """Mehrere PDFs hintereinander in einem."""
    schreiber = PdfWriter()
    for teil in teile:
        schreiber.append(PdfReader(io.BytesIO(teil)))
    puffer = io.BytesIO()
    schreiber.write(puffer)
    return puffer.getvalue()


def bilder(inhalt: bytes) -> list[str]:
    """Jede Seite eines PDFs als PNG (data-URI) für die Vorschau."""
    import pypdfium2 as pdfium

    ergebnis = []
    pdf = pdfium.PdfDocument(inhalt)
    try:
        for seite in pdf:
            bild = seite.render(scale=SKALA).to_pil().convert("RGB")
            puffer = io.BytesIO()
            bild.save(puffer, "PNG", optimize=True)
            ergebnis.append("data:image/png;base64," + base64.b64encode(puffer.getvalue()).decode())
    finally:
        pdf.close()
    return ergebnis


def _mit_bildern(html: str, eingebettet: list) -> str:
    """Grafiken der Mail (``cid:``) für die Vorschau direkt ins HTML."""
    for cid, inhalt, typ in eingebettet:
        daten = f"data:{typ};base64,{base64.b64encode(inhalt).decode()}"
        html = html.replace(f"cid:{cid}", daten)
    return re.sub(r"(?i)<script.*?</script>", "", html)


class _Zurueck(Exception):
    pass


def vorschau(p: Plan, weg: str, vorlage, benutzer, betreff=None, html=None) -> dict:
    """Genau das, was verschickt würde – ohne etwas auszustellen oder zu speichern.

    Liefert ``teile`` [(Titel, [Bilder])], bei E-Mail zusätzlich ``mail`` (an, Betreff, HTML,
    Anhang, ``text`` zum Ändern) und die ``nummer``, die die Bestätigung bekäme. ``betreff``/
    ``html``: der in der Vorschau geänderte Text der Mail."""
    ergebnis = {}
    try:
        with transaction.atomic():
            b = _ausstellen(p, benutzer.get_username(), benutzer, ausfertigen=False)
            ergebnis["nummer"] = b.nummer
            bestaetigung = bst.entwurf(b, benutzer)
            teile = []
            if weg == EMAIL:
                betreff, _text, ganz, eingebettet = mail_inhalt(p, b, vorlage, betreff, html)
                text = (
                    gestaltung.speichern(html)
                    if html and html.strip()
                    else entwurf(p, b, vorlage)[1]
                )
                ergebnis["mail"] = {"an": p.adresse.email, "betreff": betreff, "text": text,
                                    "html": _mit_bildern(ganz, eingebettet),
                                    "anhang": dateiname(b)}  # fmt: skip
            elif vorlage is not None:
                teile.append(("Dankesbrief", bilder(dankesbrief(p, b, vorlage))))
            teile.append(("Zuwendungsbestätigung", bilder(bestaetigung)))
            ergebnis["teile"] = teile
            if p.bestaetigung is None:
                raise _Zurueck  # nichts ausstellen: alles zurückrollen
    except _Zurueck:
        pass
    return ergebnis


# --- Ausführen ----------------------------------------------------------------------------------


def _vermerken(b: Zuwendungsbestaetigung, weg: str, an: str, von: str, mit_dank: bool) -> None:
    b.versandt_am, b.versandt_weg, b.versandt_an, b.versandt_von = timezone.now(), weg, an, von
    b.save(update_fields=["versandt_am", "versandt_weg", "versandt_an", "versandt_von"])
    if mit_dank:
        b.spenden.filter(bedankt_am__isnull=True).update(bedankt_am=timezone.localdate())


def _in_versaende(p: Plan, weg: str, vorlage, von: str, betreff: str, kennung: str) -> None:
    """Der Versand steht auch in der Liste „Versände“ der Serienbriefe: einzeln eine Zeile, aus
    „Bescheinigungen verschicken“ eine je Lauf (``kennung``)."""
    from apps.serienbriefe import versand as versaende
    from apps.serienbriefe.models import Versand

    versaende.eintragen(
        art=Versand.Art.EMAIL if weg == EMAIL else Versand.Art.BRIEF, von=von,
        name=vorlage.name if vorlage else "Zuwendungsbestätigung", betreff=betreff,
        auswahl="Zuwendungsbestätigung" + (" mit Dankesbrief" if vorlage else ""),
        mail_art="spenden", kennung=kennung, schluessel=[f"a:{p.adresse.pk}"], v=vorlage,
    )  # fmt: skip


def ausstellen(p: Plan, benutzer) -> Zuwendungsbestaetigung:
    """Stellt die Bestätigung aus (mit eigener Unterschrift, wenn hinterlegt) – oder nimmt die
    vorhandene."""
    with transaction.atomic():
        return _ausstellen(p, benutzer.get_username(), benutzer, ausfertigen=True)


def senden(p: Plan, vorlage, benutzer, betreff=None, html=None,
           kennung: str = "") -> Zuwendungsbestaetigung:  # fmt: skip
    """Ausstellen, dann per E-Mail senden – mit dem in der Vorschau geänderten Text, wenn es einen
    gibt. Die Bestätigung bleibt ausgestellt, auch wenn die Mail scheitert (``mail.MailFehler``
    geht an den Aufrufer); verschickt ist sie dann nicht. Ein Dankes-PDF hängt nie an: der
    Dankesbrief ist der Text der Mail."""
    if not p.adresse.email:
        raise VersandFehler("Beim Spender ist keine E-Mail-Adresse hinterlegt.")
    b = ausstellen(p, benutzer)
    betreff, text, html, eingebettet = mail_inhalt(p, b, vorlage, betreff, html)
    anhang = (dateiname(b), bst.pdf([b]), "application/pdf")
    mail.senden(betreff, text, [p.adresse.email], html=html, anhaenge=[anhang], art="spenden",
                bilder=eingebettet)  # fmt: skip
    _vermerken(b, EMAIL, p.adresse.email, benutzer.get_username(), vorlage is not None)
    _in_versaende(p, EMAIL, vorlage, benutzer.get_username(), betreff, kennung)
    return b


def drucken(p: Plan, vorlage, benutzer, kennung: str = "") -> Zuwendungsbestaetigung:
    """Ausstellen und als Brief vermerken; das PDF zum Drucken liefert ``brief_pdf()``."""
    b = ausstellen(p, benutzer)
    _vermerken(b, BRIEF, "", benutzer.get_username(), vorlage is not None)
    betreff = vorlage.betreff if vorlage else "Zuwendungsbestätigung"
    _in_versaende(p, BRIEF, vorlage, benutzer.get_username(), betreff, kennung)
    return b


def brief_pdf(b: Zuwendungsbestaetigung, vorlage) -> bytes:
    """Dankesbrief (wenn gewählt) und Bestätigung in einem PDF zum Drucken."""
    spende = b.spenden.order_by("datum", "pk").first()
    teile = [dankesbrief(planen(spende), b, vorlage)] if vorlage is not None and spende else []
    return zusammen([*teile, bst.pdf([b])])
