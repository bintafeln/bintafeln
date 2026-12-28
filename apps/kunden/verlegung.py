"""Verlegung von Kunden und Schließen von Ausgabestellen (ADR 0118).

Schließt eine Ausgabestelle, wird sie mit einem Enddatum (``Ausgabestelle.schliesst_am``) versehen;
ab dem Tag danach schiebt ``stellen_schliessen`` sie automatisch ins Archiv (``aktiv=False``) und
setzt ihre Kundengruppen inaktiv. Die Kunden verteilt man vorher je Haushalt auf andere
Kundengruppen: ``planen`` legt einen ``GeplanterWechsel`` zu einem Stichtag an, ``anwenden`` führt
am Stichtag alle fälligen Wechsel aus. Beide Funktionen laufen täglich über
``kunden.models.fristen_anwenden`` (Startseite).
"""

import datetime as dt

from django.utils import timezone


def offener(haushalt):
    """Der noch nicht ausgeführte geplante Wechsel eines Haushalts (oder None)."""
    from apps.kunden.models import GeplanterWechsel

    if haushalt is None:
        return None
    return (
        GeplanterWechsel.objects.filter(haushalt=haushalt, erledigt_am__isnull=True)
        .select_related("ziel_gruppe")
        .first()
    )


def planen(haushalt, ziel_gruppe, ab: dt.date, von: str = "", ausweis_melden: bool = False):
    """Plant die Verlegung eines Haushalts in ``ziel_gruppe`` zum Stichtag ``ab``. Ein schon
    vorhandener offener Plan wird ersetzt (je Haushalt höchstens einer). ``ausweis_melden``: am
    Stichtag steht der Haushalt bei den Ausweisen, die zu drucken sind."""
    from apps.kunden.models import GeplanterWechsel

    GeplanterWechsel.objects.filter(haushalt=haushalt, erledigt_am__isnull=True).delete()
    return GeplanterWechsel.objects.create(
        haushalt=haushalt, ziel_gruppe=ziel_gruppe, ab=ab, eingetragen_von=von[:150],
        ausweis_melden=ausweis_melden,
    )  # fmt: skip


def entfernen(haushalt) -> int:
    """Nimmt einen geplanten, noch nicht ausgeführten Wechsel wieder zurück."""
    from apps.kunden.models import GeplanterWechsel

    return GeplanterWechsel.objects.filter(haushalt=haushalt, erledigt_am__isnull=True).delete()[0]


def anwenden(heute: dt.date | None = None) -> int:
    """Führt alle fälligen Verlegungen aus (Stichtag erreicht): setzt die neue Kundengruppe, hält
    es in der Historie fest und markiert den Plan als erledigt. Eine inzwischen inaktive Zielgruppe
    bleibt offen (wird nicht ausgeführt). Liefert die Zahl der verlegten Haushalte."""
    from apps.kunden import gruppen, historie
    from apps.kunden.models import GeplanterWechsel, HaushaltEreignis

    heute = heute or timezone.localdate()
    faellig = GeplanterWechsel.objects.filter(
        erledigt_am__isnull=True, ab__lte=heute
    ).select_related("haushalt", "ziel_gruppe")
    anzahl = 0
    for wechsel in faellig:
        if not wechsel.ziel_gruppe.aktiv:
            continue
        h = wechsel.haushalt
        vorher = historie.schnappschuss(h)
        h.kundengruppe = wechsel.ziel_gruppe
        h.geaendert_am = timezone.now()
        h.geaendert_von = "automatisch"
        h.save(update_fields=["kundengruppe", "geaendert_am", "geaendert_von"])
        gruppen.pruefen(h, heute)  # ohne gültigen Ausweis keine Kundengruppe (ADR 0061)
        historie.festhalten(
            h.kundennummer, vorher, historie.schnappschuss(h),
            quelle=HaushaltEreignis.Quelle.AUTOMATIK, von="automatisch",
            zusatz="Verlegung (Ausgabestelle schließt)",
        )  # fmt: skip
        # Nach dem Umzug braucht der Haushalt einen neuen Ausweis (neue Ausgabestelle/Gruppe):
        # als Notiz vermerken, damit beim nächsten Einlass ein neuer Ausweis gedruckt wird.
        ausweis_notiz(h.kundennummer, f"Ausweis drucken (Umzug zu {wechsel.ziel_gruppe.name})")
        if wechsel.ausweis_melden:
            from apps.kunden import an_stelle

            an_stelle.ausweis_melden(h, wechsel.eingetragen_von or "automatisch",
                                     f"Wechsel zu {wechsel.ziel_gruppe.name}")  # fmt: skip
        wechsel.erledigt_am = heute
        wechsel.save(update_fields=["erledigt_am"])
        anzahl += 1
    return anzahl


def stellen_schliessen(heute: dt.date | None = None) -> int:
    """Archiviert Ausgabestellen, deren letzter Tag (``schliesst_am``) vorbei ist: setzt sie auf
    inaktiv und ihre Kundengruppen ebenfalls, damit sie nirgends mehr auftauchen. Liefert die Zahl
    der geschlossenen Stellen."""
    from apps.kunden.models import Ausgabestelle, Kundengruppe

    heute = heute or timezone.localdate()
    faellig = Ausgabestelle.objects.filter(
        aktiv=True, schliesst_am__isnull=False, schliesst_am__lt=heute
    )
    anzahl = 0
    for stelle in faellig:
        Kundengruppe.objects.filter(ausgabestelle=stelle, aktiv=True).update(aktiv=False)
        stelle.aktiv = False
        stelle.save(update_fields=["aktiv"])
        anzahl += 1
    return anzahl


def maxima_anwenden(heute: dt.date | None = None) -> int:
    """Geplante neue Maxima der Kundengruppen, deren Tag gekommen ist, werden zum Maximum
    (ADR 0174). Liefert die Zahl der geänderten Gruppen."""
    from apps.kunden.models import Kundengruppe

    heute = heute or timezone.localdate()
    anzahl = 0
    for g in Kundengruppe.objects.filter(maximum_ab__isnull=False, maximum_ab__lte=heute):
        if g.maximum_neu is not None:
            g.maximum = g.maximum_neu
        g.maximum_neu = g.maximum_ab = None
        g.save(update_fields=["maximum", "maximum_neu", "maximum_ab"])
        anzahl += 1
    return anzahl


def ausweis_notiz(kundennummer: str, text: str, von: str = "automatisch"):
    """Die Notiz „Ausweis drucken (Wechsel zu …)“ nach einem Umzug. Eine frühere solche Notiz ist
    damit überholt – der Ausweis für die alte Gruppe wird nicht mehr gebraucht – und geht still
    in den Papierkorb; es steht immer nur die jüngste am Kunden."""
    from apps.kunden.models import Notiz, notizen_in_papierkorb

    notizen_in_papierkorb(
        Notiz.objects.filter(kundennummer=kundennummer, zweck=Notiz.Zweck.AUSWEIS)
    )
    return Notiz.objects.create(kundennummer=kundennummer, text=text[:1000],
                                verfasst_von=von[:100], zweck=Notiz.Zweck.AUSWEIS)  # fmt: skip
