from django.apps import AppConfig


class LinksConfig(AppConfig):
    name = "apps.links"
    label = "links"
    verbose_name = "Links"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.links.models import Link, LinkGruppe

        reihenfolge.registrieren("links.links", Link, "einstellungen.links")
        reihenfolge.registrieren("links.gruppen", LinkGruppe, "einstellungen.links")
