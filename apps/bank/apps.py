from django.apps import AppConfig


class BankConfig(AppConfig):
    name = "apps.bank"
    label = "bank"
    verbose_name = "Kontoumsätze"

    def ready(self):
        # Reihenfolge per Ziehen in der Liste (ADR 0224)
        from apps.bank.models import Bankkonto, Kategorie
        from apps.core import reihenfolge

        reihenfolge.registrieren("bank.kategorien", Kategorie, "bank.umsaetze")
        reihenfolge.registrieren("bank.konten", Bankkonto, "bank.umsaetze")

        from apps.bank import kasse
        from apps.core import beispieldatei

        beispieldatei.registrieren(
            "kontoumsaetze", "beispiel-kontoumsaetze.xlsx", ("bank.kasse", "bank.umsaetze"),
            kasse.beispieldatei,
        )  # fmt: skip
