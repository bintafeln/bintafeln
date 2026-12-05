from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("spenden", "0013_versand")]

    operations = [
        migrations.AddField(
            model_name="spendeneinstellungen",
            name="belege_hochladen",
            field=models.BooleanField(
                default=True,
                help_text=(
                    "Für PDFs aus einem anderen Programm (z. B. WISO MeinVerein), die dem "
                    "Dankesbrief beiliegen sollen. Ausschalten, wenn Zuwendungsbestätigungen und "
                    "Dankesbriefe nur noch aus bintafeln kommen: Dann verschwinden Menüpunkt und "
                    "Auswahl beim Dankesbrief; schon hochgeladene Belege bleiben, bis sie "
                    "gelöscht werden."
                ),
                verbose_name="Belege aus anderen Programmen hochladen",
            ),
        ),
    ]
