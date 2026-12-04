from django.apps import AppConfig


class StatistikConfig(AppConfig):
    name = "apps.statistik"
    label = "statistik"
    verbose_name = "Statistik"

    def ready(self):
        # Abschnitte je Person anordnen (ADR 0225)
        from apps.core import anordnung

        anordnung.seite("statistik")
        anordnung.seite("statistik.kacheln")
