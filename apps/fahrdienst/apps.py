from django.apps import AppConfig


class FahrdienstConfig(AppConfig):
    name = "apps.fahrdienst"
    label = "fahrdienst"
    verbose_name = "Fahrdienst"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.fahrdienst.models import Tour

        reihenfolge.registrieren("fahrdienst.touren", Tour, "fahrdienst.planen")
