"""Rechnungen und Belege zu Kontoumsätzen (ADR 0273).

Rechnungen werden als Foto, PDF oder gesammelt als ZIP hochgeladen, verkleinert und verschlüsselt
abgelegt (``Beleg`` ohne ``umsatz``). Danach ordnet ein Mensch sie einer Buchung zu – einem Eingang
oder Ausgang, in einem Bankkonto oder einem Konto ohne Bank. Belege sind Buchungsbelege: Es gibt
keine Löschfrist; gelöscht wird nur von Hand, über den Papierkorb.
"""

import io
import zipfile
from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q

from apps.bank.dienst import BankFehler
from apps.bank.models import BankEinstellungen, Beleg, Umsatz
from apps.core import privatdateien

MB = 20  # je Datei
ZIP_MB = 200  # eine ZIP-Datei, ausgepackt
ZIP_DATEIEN = 300
SEITEN_HOECHSTENS = 60  # längere Scans bleiben, wie sie sind
BELEGE_HOECHSTENS = 10  # je Buchung
ENDUNGEN = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg",
            "png": "image/png", "webp": "image/webp"}  # fmt: skip
RECHT = "bank.umsaetze"


@dataclass
class Ergebnis:
    belege: list[Beleg] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)  # „Dateiname: Grund“


def _typ(name: str) -> str | None:
    """Der Dateityp nach der Endung – der Browser meldet ihn nicht verlässlich, in einer ZIP-Datei
    gar nicht. Was die Datei wirklich ist, prüft das Verkleinern."""
    return ENDUNGEN.get(name.rsplit(".", 1)[-1].lower()) if "." in name else None


def _echt(daten: bytes, typ: str) -> bool:
    """Ob der Inhalt zum Typ passt (Anfang der Datei)."""
    if typ == "application/pdf":
        return daten[:1024].lstrip().startswith(b"%PDF")
    if typ == "image/jpeg":
        return daten[:3] == b"\xff\xd8\xff"
    if typ == "image/png":
        return daten[:8] == b"\x89PNG\r\n\x1a\n"
    return daten[:4] == b"RIFF" and daten[8:12] == b"WEBP"


def pdf_verkleinern(daten: bytes, dpi: int, qualitaet: int = 70) -> bytes:
    """Ein eingescanntes PDF (keine Seite hat Text) in ``dpi`` neu speichern. Liefert die
    Originaldaten, wenn das PDF Text enthält, geschützt oder zu lang ist, nicht lesbar ist oder das
    Ergebnis nicht kleiner wäre."""
    if not dpi:
        return daten
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    try:
        leser = PdfReader(io.BytesIO(daten))
        if leser.is_encrypted or not 0 < len(leser.pages) <= SEITEN_HOECHSTENS:
            return daten
        if any((seite.extract_text() or "").strip() for seite in leser.pages):
            return daten  # echtes PDF: schon klein, Umwandeln nähme den Text
        pdf = pdfium.PdfDocument(daten)
        try:
            bilder = [s.render(scale=dpi / 72).to_pil().convert("RGB") for s in pdf]
        finally:
            pdf.close()
        puffer = io.BytesIO()
        bilder[0].save(puffer, "PDF", save_all=True, append_images=bilder[1:], resolution=dpi,
                       quality=qualitaet)  # fmt: skip
    except Exception:  # noqa: BLE001 – beschädigtes PDF: bleibt, wie es ist
        return daten
    neu = puffer.getvalue()
    return neu if len(neu) < len(daten) else daten


def verkleinern(daten: bytes, typ: str) -> bytes:
    """Fotos nach den Foto-Einstellungen der Tafel (ADR 0064), eingescannte PDFs nach
    ``BankEinstellungen.beleg_dpi``."""
    if typ != "application/pdf":
        return privatdateien._foto_verkleinern(daten, typ)
    from apps.core.models import FotoEinstellungen

    return pdf_verkleinern(daten, BankEinstellungen.laden().beleg_dpi,
                           FotoEinstellungen.laden().qualitaet or 70)  # fmt: skip


def _ablegen(name: str, daten: bytes, wer: str, umsatz: Umsatz | None) -> Beleg:
    typ = _typ(name)
    if not typ:
        raise BankFehler("nur PDF, JPG, PNG oder WebP (oder eine ZIP-Datei damit)")
    if len(daten) > MB * 1024 * 1024:
        raise BankFehler(f"größer als {MB} MB")
    if not _echt(daten, typ):
        raise BankFehler("der Inhalt passt nicht zur Endung der Datei")
    kurz = name.replace("\\", "/").rsplit("/", 1)[-1][:200]
    schon = gleiche_datei(kurz, len(daten))
    if schon is not None:
        wo = (f"hängt an der Buchung vom {schon.umsatz.datum:%d.%m.%Y}" if schon.umsatz_id
              else "ist noch keiner Buchung zugeordnet")  # fmt: skip
        raise BankFehler(f"schon hochgeladen am {schon.hochgeladen_am:%d.%m.%Y} ({wo})")
    klein = verkleinern(daten, typ)
    beleg = Beleg.objects.create(
        umsatz=umsatz, datei=privatdateien.ablegen(Beleg.ORDNER, klein), datei_typ=typ,
        dateiname=kurz, groesse=len(klein),
        groesse_vorher=len(daten), hochgeladen_von_name=wer[:150],
    )  # fmt: skip
    from apps.bank import rechnung_lesen

    rechnung_lesen.gleich_lesen(beleg, daten)  # PDF mit Text: gleich lesen und umbenennen
    return beleg


def gleiche_datei(dateiname: str, groesse_vorher: int, ausser: int | None = None) -> Beleg | None:
    """Dieselbe Datei ist schon da: gleicher Name und auf das Byte gleich groß beim Hochladen.
    Eine zugeordnete geht vor, sonst die zuerst hochgeladene."""
    if not dateiname or not groesse_vorher:
        return None
    # eine gelesene Rechnung trägt einen neuen Namen; der hochgeladene steht in den Merkmalen
    gleiche = Beleg.objects.filter(
        Q(dateiname=dateiname) | Q(erkannt__name_vorher=dateiname), groesse_vorher=groesse_vorher
    )
    if ausser is not None:
        gleiche = gleiche.exclude(pk=ausser)
    return (gleiche.filter(umsatz__isnull=False).select_related("umsatz").first()
            or gleiche.order_by("pk").first())  # fmt: skip


def _aus_zip(datei) -> list[tuple[str, bytes | None]]:
    """Die Dateien einer ZIP-Datei als (Name, Inhalt); Inhalt None = zu groß."""
    try:
        archiv = zipfile.ZipFile(datei)
    except zipfile.BadZipFile as grund:
        raise BankFehler("keine lesbare ZIP-Datei") from grund
    eintraege = [e for e in archiv.infolist() if not e.is_dir()
                 and not e.filename.rsplit("/", 1)[-1].startswith((".", "__"))
                 and not e.filename.startswith("__MACOSX/")]  # fmt: skip
    if len(eintraege) > ZIP_DATEIEN:
        raise BankFehler(f"mehr als {ZIP_DATEIEN} Dateien in der ZIP-Datei")
    if sum(e.file_size for e in eintraege) > ZIP_MB * 1024 * 1024:
        raise BankFehler(f"ausgepackt größer als {ZIP_MB} MB")
    return [(e.filename, archiv.read(e) if e.file_size <= MB * 1024 * 1024 else None)
            for e in eintraege]  # fmt: skip


def hochladen(dateien, wer: str, umsatz: Umsatz | None = None) -> Ergebnis:
    """Legt die hochgeladenen Dateien als Rechnungen ab (eine ZIP-Datei wird ausgepackt). Mit
    ``umsatz`` hängen sie gleich an dieser Buchung. Was nicht geht, steht in ``fehler`` – die
    übrigen Dateien werden trotzdem abgelegt."""
    e = Ergebnis()
    frei = BELEGE_HOECHSTENS - umsatz.belege.count() if umsatz else None
    for datei in dateien:
        name = datei.name or "Datei"
        try:
            if name.lower().endswith(".zip"):
                inhalt = _aus_zip(datei)
            else:
                inhalt = [(name, datei.read() if datei.size <= MB * 1024 * 1024 else None)]
        except BankFehler as grund:
            e.fehler.append(f"{name}: {grund}")
            continue
        for einzeln, daten in inhalt:
            try:
                if daten is None:
                    raise BankFehler(f"größer als {MB} MB")
                if frei is not None and frei <= 0:
                    raise BankFehler(f"an einer Buchung hängen höchstens {BELEGE_HOECHSTENS} "
                                     "Belege")  # fmt: skip
                e.belege.append(_ablegen(einzeln, daten, wer, umsatz))
                frei = frei - 1 if frei is not None else None
            except BankFehler as grund:
                e.fehler.append(f"{einzeln}: {grund}")
    return e


def offene():
    """Hochgeladene Rechnungen, die noch keiner Buchung zugeordnet sind – neueste zuerst."""
    return Beleg.objects.filter(umsatz__isnull=True).order_by("-hochgeladen_am", "-pk")


@transaction.atomic
def zuordnen(beleg: Beleg, umsatz: Umsatz) -> None:
    if umsatz.belege.exclude(pk=beleg.pk).count() >= BELEGE_HOECHSTENS:
        raise BankFehler(f"An einer Buchung hängen höchstens {BELEGE_HOECHSTENS} Belege.")
    beleg.umsatz = umsatz
    beleg.save(update_fields=["umsatz"])


def loesen(beleg: Beleg) -> None:
    """Die Zuordnung aufheben: Die Rechnung steht wieder bei den nicht zugeordneten."""
    beleg.umsatz = None
    beleg.save(update_fields=["umsatz"])


def entfernen(beleg: Beleg, benutzer) -> None:
    from apps.core import papierkorb

    u = beleg.umsatz
    text = (f"Beleg zur Buchung vom {u.datum:%d.%m.%Y}, {u.name or u.zweck[:60]}" if u
            else f"Rechnung {beleg.dateiname or beleg.pk} (nicht zugeordnet)")  # fmt: skip
    papierkorb.loeschen(benutzer, "Beleg zur Buchung", text, beleg, recht=RECHT)
