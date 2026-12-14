from django.db import migrations

RECHT = "touren.schliesszeiten"
# wer Touren plant oder die Schließzeiten der Ausgabestellen pflegt, trägt auch diese ein
WIE = ("touren.planen", "einstellungen.schliesszeiten")


def recht_geben(apps, schema_editor):
    """Schließzeiten der Stationen (ADR 0275): Das Recht bekommen die Rollen, die Touren planen
    oder die Schließzeiten der Ausgabestellen pflegen. Der Admin hat ohnehin alle Rechte."""
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT not in rolle.rechte and set(WIE) & set(rolle.rechte):
            rolle.rechte = [*rolle.rechte, RECHT]
            rolle.save()


def recht_nehmen(apps, schema_editor):
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save()


class Migration(migrations.Migration):
    dependencies = [("touren", "0035_schliesszeit_station"),
                    ("konten", "0019_konto_der_ausgabestelle")]  # fmt: skip

    operations = [migrations.RunPython(recht_geben, recht_nehmen)]
