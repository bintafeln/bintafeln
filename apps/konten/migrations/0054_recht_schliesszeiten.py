from django.db import migrations

RECHT = "einstellungen.schliesszeiten"


def recht_geben(apps, schema_editor):
    """Schließzeiten haben ein eigenes Recht (ADR 0238): wer sie bisher über
    „einstellungen.listen“ pflegen durfte, darf es weiter."""
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if "einstellungen.listen" in rolle.rechte and RECHT not in rolle.rechte:
            rolle.rechte = [*rolle.rechte, RECHT]
            rolle.save()


def recht_nehmen(apps, schema_editor):
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save()


class Migration(migrations.Migration):
    dependencies = [
        ("konten", "0053_arbeitszeit_automatisch"),
    ]

    operations = [migrations.RunPython(recht_geben, recht_nehmen)]
