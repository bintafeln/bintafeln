"""Führt die beiden gleichzeitig entstandenen Migrationen 0012 zusammen (Temperaturverlauf und
Zeitstempel der letzten Änderung). Ändert nichts an der Datenbank; ohne sie startet bintafeln
nicht („Conflicting migrations“)."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("gebaeude", "0012_geaendert_am"),
        ("gebaeude", "0012_temperaturverlauf"),
    ]

    operations = []
