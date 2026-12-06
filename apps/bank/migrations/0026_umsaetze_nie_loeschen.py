# Kontoumsätze werden nicht mehr von selbst gelöscht (ADR 0248): Einstellung entfällt.

from django.db import migrations


def rueckwaerts_nie_loeschen(apps, schema_editor):
    """Zurück auf eine ältere Version: dort heißt 0 „nie löschen“ – sonst löschte sie gleich in
    der nächsten Nacht alte Umsätze."""
    apps.get_model("bank", "BankEinstellungen").objects.update(aufbewahren_monate=0)


class Migration(migrations.Migration):

    dependencies = [
        ("bank", "0025_kategorieteile"),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, rueckwaerts_nie_loeschen),
        migrations.RemoveField(
            model_name="bankeinstellungen",
            name="aufbewahren_monate",
        ),
    ]
