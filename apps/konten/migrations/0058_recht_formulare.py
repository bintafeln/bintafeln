from django.db import migrations

RECHT = "formulare.drucken"
ROLLEN = ("Büro", "Ausgabestelle", "Verteilung")


def recht_geben(apps, schema_editor):
    """Formulare ausdrucken (ADR 0267) für Büro, Ausgabestellen und Verteilung; Admin hat ohnehin
    alle Rechte, andere Rollen (z. B. Fahrdienstleitung) hakt die Tafel selbst an."""
    for rolle in apps.get_model("konten", "Rolle").objects.filter(gruppe__name__in=ROLLEN):
        if RECHT not in rolle.rechte:
            rolle.rechte = [*rolle.rechte, RECHT]
            rolle.save()


def recht_nehmen(apps, schema_editor):
    for rolle in apps.get_model("konten", "Rolle").objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save()


class Migration(migrations.Migration):
    dependencies = [
        ("konten", "0057_schmuck_prozent"),
    ]

    operations = [migrations.RunPython(recht_geben, recht_nehmen)]
