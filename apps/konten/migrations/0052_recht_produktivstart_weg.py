from django.db import migrations

RECHT = "system.produktivstart"


def recht_nehmen(apps, schema_editor):
    """Den Produktivstart gibt es nicht mehr (ADR 0227): das Recht aus allen Rollen nehmen."""
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save()


class Migration(migrations.Migration):
    dependencies = [
        ("konten", "0051_rollen_ausgabestelle_verteilung"),
    ]

    # Rückwärts nichts zu tun: ein unbekanntes Recht wäre ohnehin wirkungslos
    operations = [migrations.RunPython(recht_nehmen, migrations.RunPython.noop)]
