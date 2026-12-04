from django.apps import AppConfig


class DienstplanConfig(AppConfig):
    name = "apps.dienstplan"
    label = "dienstplan"
    verbose_name = "Dienstplan"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.dienstplan.models import Aufgabe

        reihenfolge.registrieren("dienstplan.aufgaben", Aufgabe, "dienstplan.planen")
