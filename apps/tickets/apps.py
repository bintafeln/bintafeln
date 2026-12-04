from django.apps import AppConfig


class TicketsConfig(AppConfig):
    name = "apps.tickets"
    label = "tickets"
    verbose_name = "Tickets"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.tickets.models import Kategorie

        reihenfolge.registrieren("tickets.kategorien", Kategorie, "einstellungen.tickets")
