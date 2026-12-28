from django.apps import AppConfig


class SpendenConfig(AppConfig):
    name = "apps.spenden"
    label = "spenden"
    verbose_name = "Spenden"

    def ready(self):
        # Abschnitte je Person anordnen (ADR 0225)
        from apps.core import anordnung

        anordnung.seite("spenden.entwicklung")
        anordnung.seite("spenden.kacheln")

        from apps.core import beispieldatei
        from apps.spenden import importieren

        beispieldatei.registrieren("spenden", "beispiel-spenden.csv", "spenden.erfassen",
                                   importieren.beispieldatei)  # fmt: skip
