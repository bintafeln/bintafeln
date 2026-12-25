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
        self._monitorinhalt()

    @staticmethod
    def _monitorinhalt():
        """Die Tagesordnung kann auf einem Kundenmonitor oder anderen Bildschirm laufen."""
        from django.urls import reverse

        from apps.core import module

        def seite(request, daten, folgen):
            from apps.mitglieder import views

            return views.tagesordnung_auf_monitor(request, daten, folgen)

        module.monitorinhalt_anmelden(module.Monitorinhalt(
            kennung="mitglieder.tagesordnung", titel="Tagesordnung",
            recht="mitglieder.bearbeiten", seite=seite, parameter=("jahr",),
            zurueck=lambda daten: reverse("mitglieder:versammlung_zeigen") + (
                f"?jahr={daten['jahr']}" if daten.get("jahr") else ""),
        ))  # fmt: skip
