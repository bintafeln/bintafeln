"""Schon erkannte Gegenbuchungen bei PayPal mit ihrer Zahlung verknüpfen (ADR 0215, Nachtrag):
derselbe Betrag mit Minus im selben Konto, wenige Tage auseinander – die nächstliegende, jede
Zahlung nur einmal. Rückwärts bleibt nichts zu tun: Das Feld fällt mit 0037 weg."""

import datetime as dt

from django.db import migrations

TAGE = 3


def verknuepfen(apps, schema_editor):
    Umsatz = apps.get_model("bank", "Umsatz")
    vergeben = set(
        Umsatz.objects.filter(ausgleich_zu__isnull=False).values_list("ausgleich_zu_id", flat=True)
    )
    offen = Umsatz.objects.filter(
        ausgleich=True, betrag__gt=0, ausgleich_zu__isnull=True, konto__zugang__art="paypal"
    )
    for eingang in offen.order_by("datum", "pk"):
        spanne = dt.timedelta(days=TAGE)
        zahlungen = Umsatz.objects.filter(
            konto_id=eingang.konto_id, betrag=-eingang.betrag, gebuehr_zu__isnull=True,
            datum__range=(eingang.datum - spanne, eingang.datum + spanne),
        ).exclude(pk__in=vergeben)
        zahlung = min(
            zahlungen, key=lambda z: (abs((z.datum - eingang.datum).days), z.pk), default=None
        )
        if zahlung is None:
            continue
        vergeben.add(zahlung.pk)
        Umsatz.objects.filter(pk=eingang.pk).update(ausgleich_zu=zahlung)


class Migration(migrations.Migration):
    dependencies = [("bank", "0037_paypal_ausgleich_zeile")]
    operations = [migrations.RunPython(verknuepfen, migrations.RunPython.noop)]
