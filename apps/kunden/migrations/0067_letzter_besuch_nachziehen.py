"""„Letzter Besuch“ nachziehen: Besuche aus „Besuche & Konto nachtragen“ setzten ihn bisher nicht.

Setzt ihn nur dort, wo eine jüngere Abholung gespeichert ist – nie zurück auf ein früheres Datum.
Rückwärts ändert die Migration nichts (das alte, zu frühe Datum wäre ohnehin falsch)."""

from django.db import migrations, models


def nachziehen(apps, schema_editor):
    Haushalt = apps.get_model("kunden", "Haushalt")
    Abholung = apps.get_model("kunden", "Abholung")
    juengste = (Abholung.objects.filter(haushalt=models.OuterRef("pk"))
                .order_by("-datum").values("datum")[:1])  # fmt: skip
    qs = Haushalt.objects.annotate(juengste=models.Subquery(juengste)).filter(
        juengste__isnull=False
    )
    for pk, datum in qs.filter(
        models.Q(letzter_besuch__isnull=True) | models.Q(letzter_besuch__lt=models.F("juengste"))
    ).values_list("pk", "juengste"):
        Haushalt.objects.filter(pk=pk).update(letzter_besuch=datum)


class Migration(migrations.Migration):
    dependencies = [("kunden", "0066_notiz_zweck")]

    operations = [migrations.RunPython(nachziehen, migrations.RunPython.noop)]
