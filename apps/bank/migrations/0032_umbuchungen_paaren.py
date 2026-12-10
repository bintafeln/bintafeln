"""Verknüpft die schon gekennzeichneten Umbuchungen einmal paarweise mit ihrer Gegenbuchung –
nach denselben Regeln wie ``apps.bank.umbuchungen.paaren()``: anderes Konto, gleicher Betrag mit
umgekehrtem Vorzeichen, höchstens fünf Tage auseinander, ohne Kategorie, keine Spende. Ändert nur
das neue Feld; rückwärts gibt es nichts zu tun (das Feld fällt mit 0031 weg)."""

import datetime as dt

from django.db import migrations

TAGE = 5


def paaren(apps, schema_editor):
    Umsatz = apps.get_model("bank", "Umsatz")
    spanne = dt.timedelta(days=TAGE)
    vergeben = set()
    alle = Umsatz.objects.filter(umbuchung=True, gegenbuchung__isnull=True)
    for u in alle.order_by("datum", "pk").iterator():
        if u.pk in vergeben:
            continue
        kandidaten = (
            Umsatz.objects.filter(
                umbuchung=True, gegenbuchung__isnull=True, kategorie__isnull=True,
                gebuehr_zu__isnull=True, betrag=-u.betrag,
                datum__range=(u.datum - spanne, u.datum + spanne),
            )
            .exclude(konto_id=u.konto_id)
            .exclude(pk=u.pk)
            .exclude(pk__in=vergeben)
            .exclude(stand="spende")
        )  # fmt: skip
        anderer = min(kandidaten, key=lambda k: (abs((k.datum - u.datum).days), k.pk), default=None)
        if anderer is None:
            continue
        Umsatz.objects.filter(pk=u.pk).update(gegenbuchung_id=anderer.pk)
        Umsatz.objects.filter(pk=anderer.pk).update(gegenbuchung_id=u.pk)
        vergeben.update((u.pk, anderer.pk))


class Migration(migrations.Migration):
    dependencies = [
        ("bank", "0031_umbuchung_gegenbuchung"),
    ]

    operations = [
        migrations.RunPython(paaren, migrations.RunPython.noop),
    ]
