"""Probe für die Ausweisprüfung: heutiges Programm gegen fastmrz (ADR 0107). Gibt nur Anzahlen aus.
Aufgerufen von ``./betrieb ausweisvergleich``, das fastmrz dafür vorübergehend holt."""

import sys

from django.core.management.base import BaseCommand, CommandError

from apps.antraege import ausweis_scan, ausweis_vergleich


class Command(BaseCommand):
    help = "Vergleicht die Ausweisprüfung mit fastmrz an vorhandenen Nachweisen (nur Anzahlen)."

    def add_arguments(self, parser):
        parser.add_argument("--anzahl", type=int, default=100, help="Wie viele Nachweise.")
        parser.add_argument("--pfad", default="", help="Ordner, in dem fastmrz liegt.")

    def handle(self, *args, **optionen):
        if optionen["anzahl"] < 1:
            raise CommandError("Die Anzahl muss mindestens 1 sein.")
        if not ausweis_scan.aktiv():
            raise CommandError("Die Ausweisprüfung ist in den Einstellungen nicht eingeschaltet.")
        if optionen["pfad"]:
            sys.path.append(optionen["pfad"])  # ans Ende: die Pakete von bintafeln gehen vor
        try:
            # Schon hier laden: Die Prozesse je Nachweis teilen sich die Pakete dann.
            import fastmrz  # noqa: F401
            import passporteye  # noqa: F401
        except ImportError as fehler:
            raise CommandError(
                "fastmrz ist nicht installiert. Bitte ./betrieb ausweisvergleich benutzen."
            ) from fehler
        ausweis_scan.ressourcen_begrenzen()  # der Einlass geht vor (ADR 0111)

        def melden(fertig, gesamt):
            if fertig % 5 == 0 or fertig == gesamt:
                self.stdout.write(f"  {fertig} von {gesamt}")
                self.stdout.flush()

        zahlen = ausweis_vergleich.vergleichen(optionen["anzahl"], melden)
        self.stdout.write("\n" + ausweis_vergleich.bericht(zahlen))
