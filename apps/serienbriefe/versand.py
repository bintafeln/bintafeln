"""Versände nachträglich ansehen: was wurde geschrieben, was ist hinausgegangen.

Jeder Versand hält die Vorlage fest, wie sie verschickt wurde; daraus entsteht jederzeit ein
Beispiel mit einem erfundenen Empfänger (keine Personendaten). Bei Briefen liegt zusätzlich das
PDF mit allen Briefen verschlüsselt bei, solange gesendete Mails aufbewahrt werden
(``MailEinstellungen.archiv_tage``); die Mails selbst stehen im Archiv „Gesendete Mails“."""

import datetime as dt

from django.db import transaction
from django.utils import timezone

from apps.core import privatdateien
from apps.core.models import MailEinstellungen
from apps.serienbriefe import empfaenger as emp
from apps.serienbriefe import gestaltung
from apps.serienbriefe.brief import briefe_pdf
from apps.serienbriefe.models import Versand, Vorlage


def festhalten(v: Vorlage, *, art: str, von: str, auswahl: str, empfaenger: list,
               pdf: bytes | None = None, mail_art: str = "serienbrief") -> Versand:  # fmt: skip
    """Vermerkt den Versand mit der Vorlage, wie sie verschickt wurde; ``pdf`` = alle Briefe."""
    versand = Versand(von=von, art=art, vorlage=v.name, betreff=v.betreff, auswahl=auswahl,
                      anzahl=len(empfaenger), empfaenger=[e.schluessel for e in empfaenger],
                      text=v.text, fusszeile=v.fusszeile, briefkopf=v.briefkopf,
                      freie_grafiken=list(v.freie_grafiken or []), mail_art=mail_art)  # fmt: skip
    if pdf and MailEinstellungen.laden().archiv_tage:
        versand.datei = privatdateien.ablegen(Versand.ORDNER, pdf)
    versand.save()
    return versand


def eintragen(*, art: str, von: str, name: str, betreff: str, auswahl: str, mail_art: str,
              kennung: str = "", anzahl: int = 1, schluessel=(),
              v: Vorlage | None = None) -> Versand:  # fmt: skip
    """Für Versände, die nicht über „Serienbrief erstellen“ laufen (Bescheinigungen, Einladungen):
    eine Zeile in der Liste „Versände“. Geht ein Versand nach und nach hinaus, wächst unter
    derselben ``kennung`` die eine Zeile, statt je Portion eine neue zu bekommen. ``schluessel``
    (a:<Adresse>, k:<Kundennummer>) nur, wo der Versand in die Auskunft der Person gehört."""
    with transaction.atomic():
        versand = (Versand.objects.select_for_update().filter(kennung=kennung).first()
                   if kennung else None)  # fmt: skip
        if versand is None:
            versand = Versand(von=von[:150], art=art, vorlage=name[:100], betreff=betreff[:200],
                              auswahl=auswahl[:300], anzahl=0, empfaenger=[], mail_art=mail_art,
                              kennung=kennung)  # fmt: skip
            if v is not None:
                versand.text, versand.fusszeile, versand.briefkopf = (
                    v.text,
                    v.fusszeile,
                    v.briefkopf,
                )
                versand.freie_grafiken = list(v.freie_grafiken or [])
        versand.anzahl += anzahl
        versand.empfaenger = [*versand.empfaenger, *schluessel]
        versand.save()
    return versand


def hat_beispiel(versand: Versand) -> bool:
    return bool(versand.text)


def vorlage(versand: Versand) -> Vorlage:
    """Die Vorlage, wie sie verschickt wurde (nicht gespeichert)."""
    return Vorlage(name=versand.vorlage, betreff=versand.betreff, text=versand.text,
                   fusszeile=versand.fusszeile, briefkopf=versand.briefkopf,
                   freie_grafiken=versand.freie_grafiken)  # fmt: skip


def beispiel_pdf(versand: Versand) -> bytes:
    """Der Brief, wie er verschickt wurde, mit einem erfundenen Empfänger."""
    v = vorlage(versand)
    beispiel = emp.Empfaenger("vorschau", "Erika Beispiel", emp.BEISPIEL_ANSCHRIFT,
                              "erika@example.org", emp.beispiel())  # fmt: skip
    allgemein = emp.allgemein(timezone.localtime(versand.am).year)
    betreff, html = gestaltung.brief(v, beispiel, allgemein)
    return briefe_pdf([(beispiel.anschrift, betreff, html)], v)


def briefe(versand: Versand) -> bytes | None:
    """Alle verschickten Briefe als PDF, solange sie aufbewahrt werden."""
    return privatdateien.lesen(Versand.ORDNER, versand.datei) if versand.datei else None


def fristen_anwenden(jetzt=None) -> int:
    """Löscht die aufbewahrten Briefe nach derselben Frist wie gesendete Mails; der Vermerk mit
    der Vorlage bleibt (enthält keine Inhalte zu einzelnen Empfängern)."""
    tage = MailEinstellungen.laden().archiv_tage
    grenze = (jetzt or timezone.now()) - dt.timedelta(days=tage)
    alt = Versand.objects.exclude(datei="").filter(am__lt=grenze)
    for versand in alt:
        privatdateien.loeschen(Versand.ORDNER, versand.datei)
    return alt.update(datei="")
