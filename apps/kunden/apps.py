from django.apps import AppConfig


class KundenConfig(AppConfig):
    name = "apps.kunden"
    label = "kunden"
    verbose_name = "Kundenstamm"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.kunden.models import NotizVorlage, Zusatzfeld

        reihenfolge.registrieren("kunden.notizvorlagen", NotizVorlage, "einstellungen.listen")
        reihenfolge.registrieren("kunden.zusatzfelder", Zusatzfeld, "einstellungen.kundenstamm")
