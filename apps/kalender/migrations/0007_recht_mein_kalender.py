from django.db import migrations

RECHT = "kalender.mein"
# Ausgabestellen-Konten und Kiosk sind keine Personen – sie bekommen keinen eigenen Kalender
OHNE = ("Ausgabestelle", "Kiosk", "Admin")
BEISITZER = "Beisitzer"


def geben(apps, schema_editor):
    """Mein Kalender (ADR 0253): alle Rollen von Personen bekommen das neue Recht; die neue
    mitgelieferte Rolle „Beisitzer“ hat nur dieses. Der Admin hat ohnehin alle Rechte."""
    Group = apps.get_model("auth", "Group")
    Rolle = apps.get_model("konten", "Rolle")
    for rolle in Rolle.objects.exclude(gruppe__name__in=OHNE):
        if RECHT not in rolle.rechte:
            rolle.rechte = [*rolle.rechte, RECHT]
            rolle.save(update_fields=["rechte"])
    gruppe, _ = Group.objects.get_or_create(name=BEISITZER)
    Rolle.objects.get_or_create(gruppe=gruppe, defaults={
        "rechte": [RECHT], "reihenfolge": 55, "zwei_faktor_pflicht": False,
        "braucht_belehrung": False,
        "beschreibung": "Beisitzer im Vorstand: sieht die freigegebenen Termine des Vereins, "
        "ohne die Rechte des Vorstands.",
    })  # fmt: skip


def nehmen(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Rolle = apps.get_model("konten", "Rolle")
    gruppe = Group.objects.filter(name=BEISITZER).first()
    rolle = Rolle.objects.filter(gruppe=gruppe).first() if gruppe else None
    if gruppe and not gruppe.user_set.exists() and rolle and rolle.rechte == [RECHT]:
        rolle.delete()
        gruppe.delete()
    for rolle in Rolle.objects.all():
        if RECHT in rolle.rechte:
            rolle.rechte = [c for c in rolle.rechte if c != RECHT]
            rolle.save(update_fields=["rechte"])


class Migration(migrations.Migration):
    dependencies = [("kalender", "0006_mein_kalender"), ("konten", "0055_gehen_ohne_eingabe")]

    operations = [migrations.RunPython(geben, nehmen)]
