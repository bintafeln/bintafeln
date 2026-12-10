"""Hält fest, welche Sicherung die Notfall-Kopie zuletzt eingelesen hat (ADR 0270).

Aufgerufen von ``./betrieb spiegel einlesen`` nach jedem Versuch."""

from django.core.management.base import BaseCommand

from apps.core import spiegel


class Command(BaseCommand):
    help = "Stand der Notfall-Kopie festhalten (von ./betrieb spiegel einlesen)."

    def add_arguments(self, parser):
        parser.add_argument("--sicherung", default="")
        parser.add_argument("--fehler", default="")

    def handle(self, *args, **options):
        spiegel.stand_setzen(sicherung=options["sicherung"], fehler=options["fehler"])
