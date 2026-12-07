from django.apps import AppConfig


class KalenderConfig(AppConfig):
    name = "apps.kalender"
    label = "kalender"
    verbose_name = "Kalender"

    def ready(self):
        from auditlog.registry import auditlog

        from apps.kalender.models import Kalender, Zugang

        # Einstellungen eines Kalenders (wer sieht ihn) und der Zugänge im Änderungsprotokoll; das
        # Passwort nie. Termine nicht: der Abgleich mit dem Server änderte sie sonst laufend.
        auditlog.register(Kalender, exclude_fields=["abgerufen_am", "abruf_fehler"])
        auditlog.register(Zugang, exclude_fields=["passwort", "gesucht_am", "fehler"])
