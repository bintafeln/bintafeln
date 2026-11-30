"""Abholungen, die nach einem Wechsel der Ausgabestelle nachträglich übernommen wurden, standen an
der neuen Ausgabestelle, obwohl der Kunde an dem Tag noch zur alten gehörte. Diese Migration
stellt sie richtig – nur übernommene Abholungen (nicht am Einlass eingetragene), die genau an der
heutigen Stelle des Kunden stehen und in eine beendete Zeit in einer anderen Stelle fallen."""

from django.db import migrations


def berichtigen(apps, schema_editor):
    Abholung = apps.get_model("kunden", "Abholung")
    Gruppenzeit = apps.get_model("kunden", "Gruppenzeit")
    Buchung = apps.get_model("ausgabe", "Buchung")
    zeiten = Gruppenzeit.objects.filter(
        bis__isnull=False, kundengruppe__ausgabestelle__isnull=False
    ).values_list("kundennummer", "von", "bis", "kundengruppe__ausgabestelle")
    for nummer, von, bis, stelle in zeiten.order_by("von", "pk").iterator():
        abholungen = Abholung.objects.filter(
            haushalt__kundennummer=nummer, erfasst_am__isnull=True, datum__lt=bis,
            haushalt__kundengruppe__ausgabestelle__isnull=False,
        ).exclude(ausgabestelle=stelle)
        if von is not None:
            abholungen = abholungen.filter(datum__gte=von)
        for a in abholungen.select_related("haushalt__kundengruppe"):
            heute = a.haushalt.kundengruppe.ausgabestelle_id
            if a.ausgabestelle_id != heute:
                continue
            Abholung.objects.filter(pk=a.pk).update(ausgabestelle=stelle)
            # die dazu übernommenen Buchungen (Kasse je Ausgabestelle) ziehen mit
            Buchung.objects.filter(abholung_id=a.pk, ausgabestelle=heute).update(
                ausgabestelle=stelle
            )
            Buchung.objects.filter(
                haushalt_id=a.haushalt_id, datum=a.datum, importiert=True, ausgabestelle=heute
            ).update(ausgabestelle=stelle)


class Migration(migrations.Migration):
    dependencies = [
        ("kunden", "0063_wechsel_bestaetigen"),
        ("ausgabe", "0019_zusaetzliche_ausgabe"),
    ]

    operations = [migrations.RunPython(berichtigen, migrations.RunPython.noop)]
