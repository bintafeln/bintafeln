"""Newsletter schreiben und senden (ADR 0293): Entwurf mit Vorschau, Testmail, Versand in
Portionen. Jede Mail geht einzeln hinaus und trägt den Link „Newsletter abbestellen“. Wer eine
zweite Sprache hat (Kunden), bekommt Deutsch und darunter die Übersetzung – wenn es eine gibt,
die zum heutigen Text passt, sonst nur Deutsch."""

import datetime as dt
import hashlib

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.html import escape

from apps.core import html as kern_html
from apps.core import mail, spiegel
from apps.newsletter import liste
from apps.newsletter.models import GRUPPEN, Empfaenger, Rundbrief, Zustellung

RECHT = "newsletter.senden"
FEHLER_HINTEREINANDER = 3
ZUSTELLUNG_TAGE = 30
ABBESTELLEN = "Sie möchten diesen Newsletter nicht mehr bekommen? Hier können Sie ihn abbestellen:"
ABBESTELLEN_LINK = "Newsletter abbestellen"
ZWECK = "ihren Newsletter per E-Mail"
# steht in der fertigen Mail an der Stelle des Links und wird je Empfänger ersetzt
_LINK = "%%NEWSLETTER-ABBESTELLEN%%"
S = Zustellung.Stand


class VersandFehler(Exception):
    pass


def empfaenger_fuer(r: Rundbrief):
    """Wer diesen Newsletter bekäme: alle Angemeldeten, mit Gruppen nur die aus diesen, mit
    einzelnen Empfängern nur diese – nie, wer abbestellt hat."""
    alle = Empfaenger.objects.filter(stand=Empfaenger.Stand.ANGEMELDET)
    if r.an_einzelne:  # einzelne Personen gehen vor den Gruppen
        return alle.filter(pk__in=r.einzelne.values("pk"))
    gruppen = [g for g in r.gruppen if g in dict(GRUPPEN)]
    if not gruppen:
        return alle
    bedingung = Q()
    for g in gruppen:
        bedingung |= Q(**{g: True})
    return alle.filter(bedingung)


def pruefwert(r: Rundbrief) -> str:
    """Zu welchem deutschen Text eine Übersetzung gehört."""
    return hashlib.sha256(f"{r.betreff}\n{r.text}".encode()).hexdigest()[:16]


def uebersetzung(r: Rundbrief, code: str) -> dict | None:
    """Die Übersetzung in diese Sprache – nur wenn sie zum heutigen Text passt."""
    u = r.uebersetzungen.get(code) if code else None
    return u if u and u.get("zu") == pruefwert(r) and u.get("text") else None


def sprachen(r: Rundbrief) -> list[tuple[str, str, int, bool]]:
    """(Code, Name auf Deutsch, Zahl der Empfänger, übersetzt?) je zweiter Sprache."""
    from apps.antraege import sprachen as alle

    if r.entwurf:
        codes = empfaenger_fuer(r).exclude(sprache="").values_list("sprache", flat=True)
    else:
        codes = r.zustellungen.exclude(sprache="").values_list("sprache", flat=True)
    zahl: dict[str, int] = {}
    for c in codes:
        zahl[c] = zahl.get(c, 0) + 1
    return sorted(
        ((c, getattr(alle.NACH_CODE.get(c), "deutsch", c), n, bool(uebersetzung(r, c)))
         for c, n in zahl.items()),
        key=lambda z: z[1],
    )  # fmt: skip


def uebersetzen(r: Rundbrief) -> tuple[list[str], list[str]]:
    """Übersetzt Betreff, Text und den Satz zum Abbestellen mit KI (ADR 0082) in die Sprachen der
    Empfänger, für die noch keine passende Übersetzung da ist. Nur der Text der Tafel verlässt
    den Server, nie eine Adresse. Liefert (übersetzte, nicht gelungene) Sprachen."""
    from apps.antraege import uebersetzen as ki

    _nur_entwurf(r)
    if spiegel.aktiv():
        raise ki.UebersetzungsFehler(spiegel.STILL)
    fertig, offen = [], []
    for code, name, _, da in sprachen(r):
        if da:
            continue
        deutsch = {"betreff": r.betreff, "text": r.text, "abbestellen": ABBESTELLEN,
                   "abbestellen_link": ABBESTELLEN_LINK}  # fmt: skip
        neu = ki.uebersetzen(deutsch, code, zweck=ZWECK)
        r.refresh_from_db()
        if set(neu) != set(deutsch):
            offen.append(name)
            continue
        neu["text"] = str(kern_html.bereinigen(neu["text"]))
        r.uebersetzungen = {**r.uebersetzungen, code: {**neu, "zu": pruefwert(r)}}
        r.save(update_fields=["uebersetzungen"])
        fertig.append(name)
    return fertig, offen


def _nur_entwurf(r: Rundbrief) -> None:
    if not r.entwurf:
        raise VersandFehler("Dieser Newsletter ist schon abgeschickt.")


def mail_teile(r: Rundbrief, sprache: str = "") -> tuple[str, str, str, list]:
    """(Betreff, Klartext, HTML, Bilder) für eine Sprache; an der Stelle des Links zum Abbestellen
    steht noch ``_LINK`` (je Empfänger über ``fuer_empfaenger()``)."""
    from apps.antraege import sprachen as alle
    from apps.serienbriefe import gestaltung, grafiken

    u = uebersetzung(r, sprache)
    s2 = alle.NACH_CODE.get(sprache) if u else None
    teile = [("de", False, r.text, ABBESTELLEN, ABBESTELLEN_LINK)]
    if u and s2:
        teile.append((s2.code, s2.rtl, u["text"], u.get("abbestellen") or ABBESTELLEN,
                      u.get("abbestellen_link") or ABBESTELLEN_LINK))  # fmt: skip
    stuecke_html, stuecke_text = [], []
    for code, rtl, text, satz, knopf in teile:
        richtung = ' dir="rtl"' if rtl else ""
        fuss = (f'<p style="font-size:13px;color:#5b6660;margin-top:24px">{escape(satz)} '
                f'<a href="{_LINK}">{escape(knopf)}</a></p>')  # fmt: skip
        stuecke_html.append(f'<div lang="{escape(code)}"{richtung}>{text}{fuss}</div>')
        stuecke_text.append(f"{gestaltung.mail_text(text).strip()}\n\n{satz}\n{_LINK}")
    betreff = r.betreff
    if u and u.get("betreff"):
        betreff = f"{r.betreff} / {u['betreff']}"[:200]
    ganz, bilder = mail.gestaltet("<hr>".join(stuecke_html), betreff, zusatz="Newsletter")
    ganz, grafik = grafiken.fuer_mail(ganz)
    return betreff, ("\n\n" + "–" * 20 + "\n\n").join(stuecke_text), ganz, [*bilder, *grafik]


def link(basis: str, e: Empfaenger | None) -> str:
    from django.urls import reverse

    if e is None:  # Vorschau und Testmail: kein echter Link
        return basis.rstrip("/") + "/newsletter/abbestellen/…/"
    return basis.rstrip("/") + reverse("newsletter:abbestellen", args=[liste.marke(e)])


def fuer_empfaenger(teile: tuple, adresse: str) -> tuple:
    betreff, text, ganz, bilder = teile
    return betreff, text.replace(_LINK, adresse), ganz.replace(_LINK, escape(adresse)), bilder


def vorschau(r: Rundbrief, sprache: str = "", basis: str = "") -> tuple[str, str]:
    """(Betreff, HTML) zum Ansehen – ohne Logo und ohne eingebettete Bilder."""
    betreff, _, ganz, _ = fuer_empfaenger(mail_teile(r, sprache), link(basis, None))
    return betreff, ganz


def testmail(r: Rundbrief, an: str, sprache: str = "", basis: str = "") -> None:
    """Schickt den Newsletter, wie er ist, an eine einzelne Adresse – zum Ansehen im eigenen
    Mailprogramm. Der Link zum Abbestellen ist darin nicht echt."""
    if not an:
        raise VersandFehler("An Ihrem Konto steht keine E-Mail-Adresse.")
    betreff, text, ganz, bilder = fuer_empfaenger(mail_teile(r, sprache), link(basis, None))
    try:
        mail.senden(f"[Test] {betreff}"[:200], text, [an], html=ganz, bilder=bilder, art="test")
    except mail.MailFehler as fehler:
        raise VersandFehler(str(fehler)) from fehler


def portion(r: Rundbrief) -> int:
    """So viele Mails je Lauf (alle fünf Minuten), damit es je Stunde nicht mehr werden."""
    return max(r.je_stunde // 12, 1)


def dauer_stunden(r: Rundbrief, anzahl: int) -> int:
    return -(-anzahl // max(r.je_stunde, 1))


def zahlen(r: Rundbrief) -> dict[str, int]:
    if r.entwurf:
        n = empfaenger_fuer(r).count()
        return {"gesamt": n, "gesendet": 0, "fehler": 0, "offen": n, "entfaellt": 0}
    if r.anzahl_gesendet is not None:  # Zustellungen sind nach der Frist gelöscht
        return {"gesamt": r.anzahl_gesendet + (r.anzahl_fehler or 0),
                "gesendet": r.anzahl_gesendet, "fehler": r.anzahl_fehler or 0, "offen": 0,
                "entfaellt": 0}  # fmt: skip
    z = r.zustellungen
    return {
        "gesamt": z.count(), "gesendet": z.filter(stand=S.GESENDET).count(),
        "fehler": z.filter(stand=S.FEHLER).count(), "offen": z.filter(stand=S.OFFEN).count(),
        "entfaellt": z.filter(stand=S.ENTFAELLT).count(),
    }  # fmt: skip


def starten(r: Rundbrief, von: str, basis: str) -> int:
    """Aus dem Entwurf wird ein Versand an alle, die ihn heute bekämen; die erste Portion geht
    gleich hinaus. Liefert, wie viele Mails jetzt gesendet wurden."""
    _nur_entwurf(r)
    if spiegel.aktiv():
        raise VersandFehler(spiegel.STILL)
    with transaction.atomic():
        r = Rundbrief.objects.select_for_update().get(pk=r.pk)
        _nur_entwurf(r)
        wer = list(empfaenger_fuer(r).order_by("email"))
        if not wer:
            raise VersandFehler("Es gibt keine angemeldeten Empfänger für diese Auswahl.")
        Zustellung.objects.bulk_create(
            [Zustellung(rundbrief=r, empfaenger=e, email=e.email, sprache=e.sprache) for e in wer]
        )
        r.stand, r.gesendet_ab, r.hinweis = Rundbrief.Stand.LAEUFT, timezone.now(), ""
        r.basis, r.erstellt_von = basis[:200], r.erstellt_von or von[:150]
        r.save()
    return portion_senden(r)


def portion_senden(r: Rundbrief) -> int:
    """Schickt die nächste Portion. Wer inzwischen abbestellt hat, bekommt nichts mehr. Schlägt
    es mehrmals hintereinander fehl, hält der Versand an – der Grund steht am Newsletter."""
    if r.stand != Rundbrief.Stand.LAEUFT:
        return 0
    gesendet = hintereinander = 0
    fertige: dict[str, tuple] = {}  # je Sprache einmal bauen
    offene = r.zustellungen.filter(stand=S.OFFEN).select_related("empfaenger")
    for z in list(offene.order_by("pk")[: portion(r)]):
        if z.empfaenger is None or not z.empfaenger.angemeldet:
            z.stand = S.ENTFAELLT
            z.save(update_fields=["stand"])
            continue
        if z.sprache not in fertige:
            fertige[z.sprache] = mail_teile(r, z.sprache)
        betreff, text, ganz, bilder = fuer_empfaenger(
            fertige[z.sprache], link(r.basis, z.empfaenger)
        )
        try:
            mail.senden(betreff, text, [z.email], html=ganz, bilder=bilder, art="newsletter")
        except mail.MailFehler as fehler:
            z.stand, z.fehler = S.FEHLER, str(fehler)[:300]
            z.save(update_fields=["stand", "fehler"])
            hintereinander += 1
            if hintereinander >= FEHLER_HINTEREINANDER:
                r.stand = Rundbrief.Stand.ANGEHALTEN
                r.hinweis = f"Angehalten nach {hintereinander} Fehlern: {fehler}"[:300]
                r.save(update_fields=["stand", "hinweis"])
                _in_versaende(r, gesendet)
                return gesendet
            continue
        hintereinander = 0
        z.stand, z.gesendet_am, z.fehler = S.GESENDET, timezone.now(), ""
        z.save(update_fields=["stand", "gesendet_am", "fehler"])
        gesendet += 1
    if not r.zustellungen.filter(stand=S.OFFEN).exists():
        r.stand = Rundbrief.Stand.FERTIG
        r.save(update_fields=["stand"])
    _in_versaende(r, gesendet)
    return gesendet


def _in_versaende(r: Rundbrief, gesendet: int) -> None:
    """Der Newsletter steht als eine Zeile in der Liste „Versände“ der Serienbriefe und wächst mit
    jeder Portion – nur die Anzahl, nie wer."""
    from apps.serienbriefe import versand
    from apps.serienbriefe.models import Versand

    if gesendet:
        versand.eintragen(
            art=Versand.Art.EMAIL, von=r.erstellt_von, name="Newsletter", betreff=r.betreff,
            auswahl=f"Newsletter · {r.gruppen_text}", mail_art="newsletter",
            kennung=f"newsletter:{r.pk}", anzahl=gesendet,
        )  # fmt: skip


def faellige_senden() -> int:
    """Für den Befehl ``benachrichtigungen_senden`` (alle fünf Minuten): je laufendem Newsletter
    die nächste Portion."""
    laufende = Rundbrief.objects.filter(stand=Rundbrief.Stand.LAEUFT)
    return sum(portion_senden(r) for r in laufende)


def anhalten(r: Rundbrief) -> None:
    """Hält nur an, was gerade wirklich läuft – auch wenn ``r`` schon älter ist und der Versand
    inzwischen fertig wurde."""
    Rundbrief.objects.filter(pk=r.pk, stand=Rundbrief.Stand.LAEUFT).update(
        stand=Rundbrief.Stand.ANGEHALTEN, hinweis="Von Hand angehalten."
    )
    r.refresh_from_db(fields=["stand", "hinweis"])


def fortsetzen(r: Rundbrief, fehler_erneut: bool = False) -> None:
    """Weiter verschicken; ``fehler_erneut``: fehlgeschlagene noch einmal versuchen."""
    r.refresh_from_db(fields=["stand"])
    if r.stand not in (Rundbrief.Stand.ANGEHALTEN, Rundbrief.Stand.FERTIG):
        return
    if fehler_erneut:
        r.zustellungen.filter(stand=S.FEHLER).update(stand=S.OFFEN, fehler="")
    if r.zustellungen.filter(stand=S.OFFEN).exists():
        r.stand, r.hinweis = Rundbrief.Stand.LAEUFT, ""
        r.save(update_fields=["stand", "hinweis"])


def fristen_anwenden(jetzt=None) -> int:
    """Löscht die Zustellungen fertiger Newsletter einige Wochen nach dem Versand; die Zahlen
    werden vorher am Newsletter festgehalten."""
    jetzt = jetzt or timezone.now()
    grenze = jetzt - dt.timedelta(days=ZUSTELLUNG_TAGE)
    alte = Rundbrief.objects.filter(stand=Rundbrief.Stand.FERTIG, gesendet_ab__lt=grenze,
                                    anzahl_gesendet__isnull=True)  # fmt: skip
    weg = 0
    for r in alte:
        z = zahlen(r)
        r.anzahl_gesendet, r.anzahl_fehler = z["gesendet"], z["fehler"]
        r.save(update_fields=["anzahl_gesendet", "anzahl_fehler"])
        weg += r.zustellungen.all().delete()[0]
    return weg
