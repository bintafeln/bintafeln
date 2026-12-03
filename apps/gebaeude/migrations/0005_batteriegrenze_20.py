"""Batteriewarnung: Vorgabe 20 % statt 10 % – Home Assistant meldet meist nur 10er-Schritte, „unter
10 %“ hieße erst bei 0 %. Wer noch die alte Vorgabe hat, bekommt die neue."""

import django.core.validators
from django.db import migrations, models


def auf_20(apps, schema_editor):
    apps.get_model("gebaeude", "GebaeudeEinstellungen").objects.filter(warnen_unter=10).update(
        warnen_unter=20
    )


def auf_10(apps, schema_editor):
    apps.get_model("gebaeude", "GebaeudeEinstellungen").objects.filter(warnen_unter=20).update(
        warnen_unter=10
    )


class Migration(migrations.Migration):
    dependencies = [("gebaeude", "0004_batteriewarnung")]

    operations = [
        migrations.AlterField(
            model_name="gebaeudeeinstellungen",
            name="warnen_unter",
            field=models.PositiveSmallIntegerField(
                default=20,
                help_text=(
                    "Liegt eine Batterie darunter, kommt die Eule. Home Assistant meldet meist nur "
                    "10er-Schritte – bei 20 kommt sie also ab 10 %. 0 schaltet die Warnung aus."
                ),
                validators=[django.core.validators.MaxValueValidator(100)],
                verbose_name="Warnen unter … %",
            ),
        ),
        migrations.RunPython(auf_20, auf_10),
    ]
