from django.apps import AppConfig


class MitgliederConfig(AppConfig):
    name = "apps.mitglieder"
    label = "mitglieder"
    verbose_name = "Mitglieder"

    def ready(self):
        from apps.core import reihenfolge
        from apps.mitglieder.models import Tagesordnungspunkt

        reihenfolge.registrieren("mitglieder.tagesordnung", Tagesordnungspunkt,
                                 "mitglieder.bearbeiten")  # fmt: skip
