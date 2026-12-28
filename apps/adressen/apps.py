from django.apps import AppConfig


class AdressenConfig(AppConfig):
    name = "apps.adressen"
    label = "adressen"
    verbose_name = "Adressbuch"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.adressen.models import AdressKategorie
        from apps.core import reihenfolge

        reihenfolge.registrieren("adressen.kategorien", AdressKategorie, "einstellungen.listen")

        from apps.adressen import abos
        from apps.core import beispieldatei

        beispieldatei.registrieren("dauerspender", "beispiel-dauerspender.xlsx",
                                   "adressen.bankdaten", abos.beispieldatei)  # fmt: skip
