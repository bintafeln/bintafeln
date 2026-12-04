from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Grundfunktionen"

    def ready(self):
        from apps.core import reihenfolge
        from apps.core.models import UebergabeNotiz

        reihenfolge.registrieren("core.uebergabe", UebergabeNotiz, "system.uebergabe")
