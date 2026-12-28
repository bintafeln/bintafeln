from django.apps import AppConfig


class TourenConfig(AppConfig):
    name = "apps.touren"
    label = "touren"
    verbose_name = "Touren und Stationen"

    def ready(self):
        from apps.core import beispieldatei
        from apps.touren import importieren, importieren_touren

        beispieldatei.registrieren("stationen", "stationen.csv", "touren.importieren",
                                   importieren.beispieldatei)  # fmt: skip
        beispieldatei.registrieren("tourstationen", "tourstationen.csv", "touren.importieren",
                                   importieren_touren.beispieldatei)  # fmt: skip

        # Stationen und ihre Einträge im Adressbuch gleichen sich in beide Richtungen ab (ADR 0184)
        from django.db.models.signals import post_save, pre_save

        from apps.adressen.models import Adresse
        from apps.kunden.models import Ausgabestelle
        from apps.touren import adressbuch, ausgabestellen
        from apps.touren.models import Station

        for modell in (Station, Adresse):
            pre_save.connect(adressbuch.vor_speichern, sender=modell,
                             dispatch_uid=f"touren-abgleich-vor-{modell.__name__}")  # fmt: skip
            post_save.connect(adressbuch.nach_speichern, sender=modell,
                              dispatch_uid=f"touren-abgleich-nach-{modell.__name__}")  # fmt: skip
        post_save.connect(ausgabestellen.nach_speichern, sender=Ausgabestelle,
                          dispatch_uid="touren-ausgabestelle-nach")  # fmt: skip

        # Geänderte Schließzeit: gestrichene Touren im Fahrerplan nachziehen (ADR 0234)
        from django.db.models.signals import post_delete, pre_delete

        from apps.ausgabe.models import Schliesszeit
        from apps.touren import schliessung
        from apps.touren.models import StationsSchliesszeit

        for modell in (Schliesszeit, StationsSchliesszeit):
            kurz = modell.__name__
            post_save.connect(schliessung.nach_speichern, sender=modell,
                              dispatch_uid=f"touren-schliesszeit-nach-{kurz}")  # fmt: skip
            # gelöscht: Touren, die nur deshalb gestrichen waren, fahren wieder (ADR 0275)
            pre_delete.connect(schliessung.vor_loeschen, sender=modell,
                               dispatch_uid=f"touren-schliesszeit-vor-loeschen-{kurz}")  # fmt: skip
            post_delete.connect(schliessung.nach_loeschen, sender=modell,
                                dispatch_uid=f"touren-schliesszeit-geloescht-{kurz}")  # fmt: skip

        # Abschnitte der Statistik je Person anordnen (ADR 0225)
        from apps.core import anordnung

        anordnung.seite("touren.statistik")
        anordnung.seite("touren.kacheln")

        # Reihenfolge der Fahrzeuge per Ziehen in der Liste (ADR 0224)
        from apps.core import reihenfolge
        from apps.touren.models import Fahrzeug

        reihenfolge.registrieren("touren.fahrzeuge", Fahrzeug, "touren.planen")
