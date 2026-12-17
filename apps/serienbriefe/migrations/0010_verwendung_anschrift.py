from django.db import migrations, models

NAME = "Bitte um die Anschrift (Spende)"
BETREFF = "Ihre Spende an {tafel}: Für die Zuwendungsbestätigung fehlt uns Ihre Anschrift"
TEXT = (
    "<p>{anrede}</p>"
    "<p>herzlichen Dank für Ihre Spende an {tafel}. Sie hilft uns sehr.</p>"
    "<p>Gern stellen wir Ihnen dafür eine Zuwendungsbestätigung (Spendenbescheinigung) aus. Dazu "
    "brauchen wir Ihre vollständige Anschrift: <strong>Name, Straße und Hausnummer, Postleitzahl "
    "und Ort</strong>.</p>"
    "<p>Bitte antworten Sie einfach auf diese E-Mail und schreiben Sie uns Ihre Anschrift. "
    "Wünschen Sie keine Bestätigung, müssen Sie nichts weiter tun.</p>"
    "<p>Mit freundlichen Grüßen<br>{tafel}</p>"
)


def vorlage_anlegen(apps, schema_editor):
    """Liefert eine fertige Vorlage mit, wenn die Tafel noch keine dafür gekennzeichnet hat."""
    Vorlage = apps.get_model("serienbriefe", "Vorlage")
    if Vorlage.objects.filter(verwendung="anschrift").exists():
        return
    name, n = NAME, 2
    while Vorlage.objects.filter(name=name).exists():
        name, n = f"{NAME} {n}", n + 1
    Vorlage.objects.create(name=name, betreff=BETREFF, text=TEXT, verwendung="anschrift")


class Migration(migrations.Migration):
    dependencies = [("serienbriefe", "0009_verwendung_sachspende")]

    operations = [
        migrations.AlterField(
            model_name="vorlage",
            name="verwendung",
            field=models.CharField(
                blank=True,
                choices=[
                    ("geburtstag", "Glückwunsch zum Geburtstag (E-Mail an Mitarbeitende)"),
                    ("geburtstag_nach", "Glückwunsch nachträglich (E-Mail an Mitarbeitende)"),
                    ("spendendank",
                     "Dank für eine Geldspende (beim Verschicken der Zuwendungsbestätigung)"),
                    ("spendendank_sach",
                     "Dank für eine Sachspende (beim Verschicken der Zuwendungsbestätigung)"),
                    ("anschrift",
                     "Bitte um die Anschrift (E-Mail an Spender ohne vollständige Anschrift)"),
                ],
                help_text="Mit „Glückwunsch zum Geburtstag“ bietet der Geburtstagsbrief diese Vorlage als E-Mail an das Geburtstagskind an; „nachträglich“ für alle, denen man erst nach dem Tag schreibt. Je Verwendung gilt eine Vorlage – die zuletzt gewählte.",
                max_length=20,
                verbose_name="Verwendung",
            ),
        ),
        # Die mitgelieferte Vorlage bleibt beim Zurückgehen stehen: Die Tafel kann sie geändert haben.
        migrations.RunPython(vorlage_anlegen, migrations.RunPython.noop),
    ]
