"""Jahreshauptversammlung vorbereiten (ADR 0262): Einladung über den Serienbrief, Teilnehmerliste
der Mitglieder zum Unterschreiben und Abschnitte der Module (z. B. Finanzbericht).

Die Teilnehmerliste zeigt Anschrift und E-Mail, damit jedes Mitglied seine Angaben prüfen kann;
daneben ist Platz für Änderungen (oder eine fehlende E-Mail-Adresse) und die Unterschrift."""

import datetime as dt

from django.db.models import Q
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from apps.core.pdf import Pdf
from apps.mitglieder.models import Mitglied

KOPF = ["Nr.", "Name", "Anschrift", "E-Mail", "Änderungen (Anschrift, E-Mail)", "Unterschrift"]
BREITEN = [0.06, 0.17, 0.21, 0.19, 0.20, 0.17]
HINWEIS = (
    "Bitte prüfen Sie Ihre Anschrift und Ihre E-Mail-Adresse. Stimmt etwas nicht mehr oder fehlt "
    "Ihre E-Mail-Adresse, tragen Sie sie bitte in der Spalte „Änderungen“ ein. Mit Ihrer "
    "Unterschrift bestätigen Sie Ihre Teilnahme."
)


def mitglieder_am(tag: dt.date):
    """Wer am Tag der Versammlung Mitglied ist, nach Name sortiert."""
    return sorted(
        Mitglied.objects.select_related("adresse", "adresse__konto").filter(
            Q(austritt__isnull=True) | Q(austritt__gte=tag), eintritt__lte=tag
        ),
        key=lambda m: (
            (m.adresse.nachname or m.adresse.organisation or m.adresse.name).lower(),
            (m.adresse.vorname or "").lower(),
        ),
    )


def _name(m: Mitglied) -> str:
    a = m.adresse
    if a.art == a.Art.ORGANISATION:
        return a.name
    teile = [a.nachname, a.vorname]
    return ", ".join(t for t in teile if t) or a.name


def _anschrift(m: Mitglied) -> str:
    a = m.adresse
    ort = " ".join(t for t in (a.plz, a.ort) if t)
    return ", ".join(t for t in (a.zusatz, a.strasse, ort) if t)


def zeilen(tag: dt.date) -> list[list[str]]:
    """Je Mitglied Nummer, Name, Anschrift, E-Mail und zwei leere Felder zum Schreiben."""
    return [[m.nummer, _name(m), _anschrift(m), m.adresse.mail, "", ""] for m in mitglieder_am(tag)]


def _frei():
    # Wirklich leer (ein leerer Text würde im PDF als „–“ erscheinen) und hoch genug zum Schreiben
    return Spacer(1, 9 * mm)


def teilnehmerliste_pdf(tag: dt.date) -> bytes:
    """Teilnehmerliste im Querformat mit Gitter und Platz zum Schreiben."""
    pdf = Pdf(f"Jahreshauptversammlung am {tag:%d.%m.%Y}", "Teilnehmerliste der Mitglieder",
              seitengroesse=landscape(A4))  # fmt: skip
    pdf.absatz(HINWEIS)
    pdf.abstand()
    daten = [[w if w else _frei() for w in z] for z in zeilen(tag)]
    pdf.tabelle(KOPF, daten, breiten=BREITEN, gitter=True, luft=True)
    return pdf.erzeugen()


def tagesordnung(jahr: int) -> list:
    """Die Punkte der Tagesordnung dieses Jahres in ihrer Reihenfolge."""
    from apps.mitglieder.models import Tagesordnungspunkt

    return list(Tagesordnungspunkt.objects.filter(jahr=jahr).order_by("reihenfolge", "pk"))


def vorjahr(jahr: int) -> int | None:
    """Das jüngste frühere Jahr mit einer Tagesordnung – von dort lässt sie sich übernehmen."""
    from apps.mitglieder.models import Tagesordnungspunkt

    return (Tagesordnungspunkt.objects.filter(jahr__lt=jahr).order_by("-jahr")
            .values_list("jahr", flat=True).first())  # fmt: skip


def uebernehmen(von: int, nach: int) -> int:
    """Kopiert die Tagesordnung eines früheren Jahres in ein Jahr, das noch keine hat: Punkte,
    Unterpunkte und Reihenfolge, dazu Links und Seiten des Programms zum Zeigen (z. B. den
    Finanzbericht). Hochgeladene Dateien gehören zum alten Jahr und bleiben dort. Gibt die Zahl
    der übernommenen Punkte zurück; 0, wenn das Zieljahr schon Punkte hat."""
    from django.db import transaction

    from apps.mitglieder.models import PunktInhalt, Tagesordnungspunkt

    if Tagesordnungspunkt.objects.filter(jahr=nach).exists():
        return 0
    with transaction.atomic():
        alte = tagesordnung(von)
        for alt in alte:
            neu = Tagesordnungspunkt.objects.create(
                jahr=nach, titel=alt.titel, unterpunkte=alt.unterpunkte, reihenfolge=alt.reihenfolge
            )
            for i in alt.inhalte.exclude(art=PunktInhalt.Art.DATEI):
                PunktInhalt.objects.create(punkt=neu, titel=i.titel, art=i.art, link=i.link,
                                           seite=i.seite)  # fmt: skip
    return len(alte)


def tagesordnung_text(jahr: int) -> str:
    """Die Tagesordnung als Liste „TOP 1: …“, je Zeile ein Punkt, Unterpunkte als a), b) …
    darunter – für den Platzhalter ``{tagesordnung}`` der Einladung. Ohne Punkte leer."""
    zeilen = []
    for nr, punkt in enumerate(tagesordnung(jahr), start=1):
        zeilen.append(f"TOP {nr}: {punkt.titel}")
        zeilen += [f"{buchstabe(i)}) {u}" for i, u in enumerate(punkt.unterpunkt_liste)]
    return "\n".join(zeilen)


def buchstabe(i: int) -> str:
    """a, b, … z, aa, ab … für die Unterpunkte."""
    return (buchstabe(i // 26 - 1) if i >= 26 else "") + chr(97 + i % 26)


# --- Versammlung durchführen (ADR 0287) ----------------------------------------------------------

OFFEN, AKTUELL, ERLEDIGT = "offen", "aktuell", "erledigt"


def _lauf(jahr: int):
    from apps.mitglieder.models import Versammlungslauf

    return Versammlungslauf.objects.get_or_create(jahr=jahr)[0]


def stand(jahr: int) -> list[dict]:
    """Die Tagesordnung mit dem Zustand je Punkt: erledigt (alles vor dem laufenden Punkt, am Ende
    alles), aktuell, offen."""
    from apps.mitglieder.models import Versammlungslauf

    punkte = tagesordnung(jahr)
    lauf = Versammlungslauf.objects.filter(jahr=jahr).first()
    aktuell = lauf.punkt_id if lauf else None
    fertig = bool(lauf and lauf.fertig)
    stelle = next((i for i, p in enumerate(punkte) if p.pk == aktuell), None)
    zeilen = []
    for i, p in enumerate(punkte):
        if fertig or (stelle is not None and i < stelle):
            zustand = ERLEDIGT
        else:
            zustand = AKTUELL if i == stelle else OFFEN
        zeilen.append({"punkt": p, "nr": i + 1, "zustand": zustand})
    return zeilen


def schritt(jahr: int, aktion: str, punkt_pk: int | None = None) -> None:
    """Weiter, zurück, von vorn oder zu einem bestimmten Punkt. „Weiter“ nach dem letzten Punkt
    beendet die Versammlung (alles erledigt), „zurück“ vom ersten führt vor den Beginn."""
    punkte = tagesordnung(jahr)
    lauf = _lauf(jahr)
    stelle = next((i for i, p in enumerate(punkte) if p.pk == lauf.punkt_id), None)
    if aktion == "vorn" or not punkte:
        neu, fertig = None, False
    elif aktion == "punkt":
        neu = next((p for p in punkte if p.pk == punkt_pk), None)
        if neu is None:
            return
        fertig = False
    elif aktion == "weiter":
        if lauf.fertig:
            return
        nach = 0 if stelle is None else stelle + 1
        neu, fertig = (punkte[nach], False) if nach < len(punkte) else (None, True)
    elif aktion == "zurueck":
        if lauf.fertig:
            neu, fertig = punkte[-1], False
        elif stelle is None:
            return
        else:
            neu, fertig = (punkte[stelle - 1] if stelle else None), False
    else:
        return
    lauf.punkt, lauf.fertig = neu, fertig
    lauf.inhalt, lauf.seite = None, 1  # ein gezeigter Inhalt schließt sich
    lauf.save()


# --- Inhalte je Punkt (ADR 0288) -----------------------------------------------------------------

BILDER = {"image/jpeg", "image/png", "image/webp", "image/gif"}
VIDEOS = {"video/mp4", "video/webm", "video/quicktime"}
ERLAUBT = BILDER | VIDEOS | {"application/pdf"}
SEITE_BREITE = 1600  # Pixel der Seitenbilder eines PDFs


class InhaltFehler(ValueError):
    pass


def _grenze() -> int:
    from apps.mitglieder.models import MitgliederEinstellungen

    return MitgliederEinstellungen.laden().versammlung_max_mb * 1024 * 1024


def _teil(kennung: str):
    import re

    from apps.core import privatdateien
    from apps.mitglieder.models import PunktInhalt

    if not re.fullmatch(r"[0-9a-f]{32}", kennung or ""):
        raise InhaltFehler("Das Hochladen ist fehlgeschlagen. Bitte noch einmal versuchen.")
    return privatdateien.pfad(PunktInhalt.ORDNER, f"{kennung}.teil")


def _alte_teile_entfernen(ordner) -> None:
    """Liegen gebliebene Stücke abgebrochener Uploads (älter als ein Tag) wegräumen."""
    import time

    for rest in ordner.glob("*.teil"):
        if time.time() - rest.stat().st_mtime > 86400:
            rest.unlink(missing_ok=True)


def _passt_zum_typ(kopf: bytes, typ: str) -> bool:
    """Der Anfang der Datei muss zum angegebenen Typ passen – den Typ nennt der Browser."""
    if typ == "application/pdf":
        return kopf.startswith(b"%PDF")
    if typ == "video/webm":
        return kopf.startswith(b"\x1a\x45\xdf\xa3")
    if typ in VIDEOS:
        return kopf[4:8] == b"ftyp"
    return (kopf.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8"))
            or (kopf.startswith(b"RIFF") and kopf[8:12] == b"WEBP"))  # fmt: skip


def stueck_annehmen(punkt, *, kennung: str, ab: int, stueck, letztes: bool, name: str,
                    typ: str, titel: str = ""):  # fmt: skip
    """Ein Stück einer Datei annehmen (ADR 0288). Große Dateien kommen in Stücken, damit weder
    der Arbeitsspeicher noch die Zeitgrenze einer einzelnen Anfrage sie begrenzt; eine kleine
    Datei ist ein einziges Stück. Mit dem letzten Stück entsteht der Inhalt (Rückgabe), vorher
    ``None``. Dokumente und Bilder werden verschlüsselt, Videos bleiben unverschlüsselt."""
    import uuid

    from apps.core import privatdateien
    from apps.mitglieder.models import PunktInhalt

    typ = (typ or "").lower()
    if typ not in ERLAUBT:
        raise InhaltFehler("Bitte ein PDF, ein Bild (JPG, PNG, WebP, GIF) oder ein Video "
                           "(MP4, WebM, MOV) hochladen.")  # fmt: skip
    teil = _teil(kennung)
    teil.parent.mkdir(parents=True, exist_ok=True)
    if ab == 0:
        _alte_teile_entfernen(teil.parent)
        teil.unlink(missing_ok=True)
    bisher = teil.stat().st_size if teil.exists() else 0
    if ab != bisher:
        teil.unlink(missing_ok=True)
        raise InhaltFehler("Das Hochladen ist durcheinandergeraten. Bitte noch einmal versuchen.")
    grenze = _grenze()
    if bisher + stueck.size > grenze:
        teil.unlink(missing_ok=True)
        raise InhaltFehler(
            f"Die Datei ist größer als {grenze // (1024 * 1024)} MB. Die Grenze steht unter "
            "Verein → Einstellungen → Mitglieder; sehr große Videos besser als Link hinterlegen."
        )
    with teil.open("ab") as f:
        for brocken in stueck.chunks():
            f.write(brocken)
    if not letztes:
        return None
    groesse = teil.stat().st_size
    with teil.open("rb") as f:
        kopf = f.read(16)
    if not _passt_zum_typ(kopf, typ):
        teil.unlink(missing_ok=True)
        raise InhaltFehler("Der Inhalt der Datei passt nicht zu ihrem Typ.")
    if typ in VIDEOS:
        datei = f"{uuid.uuid4().hex}{PunktInhalt.VIDEO_ENDUNG}"
        teil.rename(privatdateien.pfad(PunktInhalt.ORDNER, datei))
    else:
        datei = privatdateien.ablegen(PunktInhalt.ORDNER, teil.read_bytes())
        teil.unlink(missing_ok=True)
    return PunktInhalt.objects.create(
        punkt=punkt, titel=(titel or name or "Datei")[:200], art=PunktInhalt.Art.DATEI,
        datei=datei, dateiname=(name or "")[:200], typ=typ, groesse=groesse,
    )  # fmt: skip


def bereich(inhalt, kopfzeile: str, hoechstens: int = 2 * 1024 * 1024):
    """Ein Stück eines Videos für ``Range``-Anfragen (Spulen; das iPad spielt sonst nichts ab):
    (Bytes, Anfang, Ende, Gesamtgröße) – höchstens ``hoechstens`` je Anfrage – oder ``None``."""
    import re

    from apps.core import privatdateien

    datei = privatdateien.pfad(inhalt.ORDNER, inhalt.datei)
    if not datei.exists():
        return None
    gesamt = datei.stat().st_size
    treffer = re.fullmatch(r"bytes=(\d*)-(\d*)", (kopfzeile or "").strip())
    anfang, ende = 0, gesamt - 1
    if treffer and (treffer[1] or treffer[2]):
        if treffer[1]:
            anfang = int(treffer[1])
            ende = int(treffer[2]) if treffer[2] else gesamt - 1
        else:  # „die letzten n Bytes“
            anfang = max(gesamt - int(treffer[2]), 0)
    ende = min(ende, gesamt - 1, anfang + hoechstens - 1)
    if anfang > ende:
        return None
    with datei.open("rb") as f:
        f.seek(anfang)
        return f.read(ende - anfang + 1), anfang, ende, gesamt


def programmseiten() -> list[tuple[str, str]]:
    """Seiten des Programms, die sich an einen Punkt hängen lassen (z. B. der Finanzbericht)."""
    from apps.core import module

    return [(k, i.titel) for k, i in sorted(module.monitorinhalte().items())
            if k != "mitglieder.tagesordnung"]  # fmt: skip


def inhalt_adresse(inhalt, zurueck: str = "") -> str:
    """Wohin ein Link oder eine Programmseite führt ("" bei Dateien oder abgeschaltetem Modul)."""
    from urllib.parse import urlencode

    from apps.core import module

    if inhalt.art == inhalt.Art.LINK:
        return inhalt.link
    seite = module.monitorinhalte().get(inhalt.seite) if inhalt.art == inhalt.Art.SEITE else None
    if seite is None:
        return ""
    adresse = seite.zurueck({"jahr": str(inhalt.punkt.jahr)})
    if zurueck:
        adresse += ("&" if "?" in adresse else "?") + urlencode({"zurueck": zurueck})
    return adresse


def gezeigt(jahr: int):
    """Die Datei, die gerade statt der Tagesordnung gezeigt wird, mit Seite und Seitenzahl –
    oder ``None``."""
    from apps.mitglieder.models import Versammlungslauf

    lauf = Versammlungslauf.objects.filter(jahr=jahr).select_related("inhalt").first()
    if lauf is None or lauf.inhalt is None:
        return None
    inhalt = lauf.inhalt
    anzahl = seitenzahl(inhalt) if inhalt.sorte == "pdf" else 1
    return {"inhalt": inhalt, "seite": min(max(lauf.seite, 1), max(anzahl, 1)), "seiten": anzahl}


def zeigen(jahr: int, aktion: str, inhalt_pk: int | None = None) -> None:
    """Eine Datei des Jahres zeigen, schließen oder in einem PDF blättern."""
    from apps.mitglieder.models import PunktInhalt

    lauf = _lauf(jahr)
    if aktion == "inhalt":
        inhalt = PunktInhalt.objects.filter(pk=inhalt_pk, punkt__jahr=jahr,
                                            art=PunktInhalt.Art.DATEI).first()  # fmt: skip
        if inhalt is None:
            return
        lauf.inhalt, lauf.seite = inhalt, 1
    elif aktion == "inhalt_zu":
        lauf.inhalt, lauf.seite = None, 1
    elif aktion in ("seite_vor", "seite_zurueck") and lauf.inhalt_id:
        anzahl = seitenzahl(lauf.inhalt)
        lauf.seite = min(max(lauf.seite + (1 if aktion == "seite_vor" else -1), 1), max(anzahl, 1))
    else:
        return
    lauf.save()


def _pdf(inhalt):
    import pypdfium2 as pdfium

    from apps.core import privatdateien

    daten = privatdateien.lesen(inhalt.ORDNER, inhalt.datei)
    return pdfium.PdfDocument(daten) if daten else None


def seitenzahl(inhalt) -> int:
    try:
        pdf = _pdf(inhalt)
        return len(pdf) if pdf else 0
    except Exception:  # noqa: BLE001 – beschädigtes PDF: wie eine leere Datei
        return 0


def seite_png(inhalt, nr: int) -> bytes | None:
    """Eine Seite des PDFs als Bild – so lässt es sich auf jedem Bildschirm blättern."""
    import io

    try:
        pdf = _pdf(inhalt)
        if pdf is None or not 1 <= nr <= len(pdf):
            return None
        seite = pdf[nr - 1]
        bild = seite.render(scale=SEITE_BREITE / max(seite.get_width(), 1)).to_pil().convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


def marke(inhalt) -> str:
    """Kennung für den Abruf ohne Anmeldung (Bildschirm): gilt nur, solange genau dieser Inhalt
    gezeigt wird."""
    from django.core.signing import Signer

    return Signer(salt="versammlung-inhalt").sign(str(inhalt.pk))


def aus_marke(wert: str):
    """Der Inhalt zur Marke – nur, wenn er gerade in seiner Versammlung gezeigt wird."""
    from django.core.signing import BadSignature, Signer

    from apps.mitglieder.models import PunktInhalt, Versammlungslauf

    try:
        pk = int(Signer(salt="versammlung-inhalt").unsign(wert))
    except (BadSignature, ValueError):
        return None
    inhalt = PunktInhalt.objects.filter(pk=pk).select_related("punkt").first()
    if inhalt is None or not Versammlungslauf.objects.filter(jahr=inhalt.punkt.jahr,
                                                             inhalt=inhalt).exists():  # fmt: skip
        return None
    return inhalt
