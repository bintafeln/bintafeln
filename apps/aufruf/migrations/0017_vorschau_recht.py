from django.db import migrations

RECHT = "aufruf.vorschau"
# Wer den Monitor schon einstellt oder Gebäude schaltet, bekommt die kleine Vorschau dazu
MIT = {"einstellungen.aufruf", "gebaeude.schalten"}


def recht_geben(apps, schema_editor):
    """Kundenmonitor als Vorschau sehen (ADR 0230)."""
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT not in rolle.rechte and (MIT & set(rolle.rechte) or rolle.gruppe.name == "Büro"):
            rolle.rechte = [*rolle.rechte, RECHT]
            rolle.save()


def recht_nehmen(apps, schema_editor):
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save()


class Migration(migrations.Migration):
    dependencies = [("aufruf", "0016_homepage"), ("konten", "0052_recht_produktivstart_weg")]

    operations = [migrations.RunPython(recht_geben, recht_nehmen)]
