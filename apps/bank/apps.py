from django.apps import AppConfig


class BankConfig(AppConfig):
    name = "apps.bank"
    label = "bank"
    verbose_name = "Kontoumsätze"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.bank.models import Kategorie
        from apps.core import reihenfolge

        reihenfolge.registrieren("bank.kategorien", Kategorie, "bank.umsaetze")
