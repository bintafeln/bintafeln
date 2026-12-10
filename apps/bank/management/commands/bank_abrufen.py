"""Automatischer Abruf der Kontoumsätze (ADR 0187). Läuft im App-Container alle fünf Minuten
(docker/entrypoint.sh) und tut nur etwas, wenn das Modul eingeschaltet ist und ein Zugang heute
noch fällig ist; von Hand: python manage.py bank_abrufen"""

from django.core.management.base import BaseCommand

from apps.core import module, spiegel


class Command(BaseCommand):
    help = "Kontoumsätze der Zugänge mit automatischem Abruf holen, wenn sie heute fällig sind."

    def handle(self, *args, **options):
        if not module.aktiv("bank") or spiegel.aktiv():  # Notfall-Kopie ruft nie ab (ADR 0270)
            return
        from apps.bank import ablauf

        anzahl = ablauf.nachts()
        if anzahl:
            self.stdout.write(f"{anzahl} Bankzugang/-zugänge automatisch abgerufen.")
