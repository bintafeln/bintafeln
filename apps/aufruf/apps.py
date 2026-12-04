from django.apps import AppConfig


class AufrufConfig(AppConfig):
    name = "apps.aufruf"
    label = "aufruf"
    verbose_name = "Aufruf"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.aufruf.models import AufrufInfo
        from apps.core import reihenfolge

        reihenfolge.registrieren("aufruf.infos", AufrufInfo, "einstellungen.aufruf")
