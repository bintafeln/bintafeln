"""Gebäude (ADR 0212): Geräte und Sensoren aus Home Assistant – anzeigen, schalten, warnen.

Home Assistant meldet sich selbst bei bintafeln (im Heimnetz wird nichts geöffnet): Es schickt die
Zustände der gewählten Geräte und holt dabei ab, was zu schalten ist.
"""

from auditlog.registry import auditlog
from django.db import models


class GebaeudeEinstellungen(models.Model):
    """Verbindung zu Home Assistant (Singleton). Der Schlüssel wird nur als Prüfwert gespeichert."""

    EINZIGE_ID = 1

    schluessel_hash = models.CharField(max_length=64, blank=True, editable=False)
    schluessel_vom = models.DateTimeField(null=True, blank=True, editable=False)
    letzter_kontakt = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Einstellungen Gebäude"
        verbose_name_plural = "Einstellungen Gebäude"

    def __str__(self):
        return "Einstellungen Gebäude"

    @classmethod
    def laden(cls):
        return cls.objects.get_or_create(pk=cls.EINZIGE_ID)[0]


class Geraet(models.Model):
    """Ein Gerät oder Sensor aus Home Assistant. Angelegt wird es beim ersten Melden; ob es auf
    der Seite steht und sich schalten lässt, entscheidet die Tafel."""

    class Art(models.TextChoices):
        HEIZUNG = "heizung", "Heizung"
        FENSTER = "fenster", "Fenster oder Tür"
        LICHT = "licht", "Licht oder Schalter"
        STROM = "strom", "Stromverbrauch"
        BATTERIE = "batterie", "Batterie"
        SONSTIGES = "sonstiges", "Sonstiger Wert"

    kennung = models.CharField("Kennung in Home Assistant", max_length=255, unique=True,
                               editable=False)  # fmt: skip
    name = models.CharField("Name", max_length=100)
    art = models.CharField("Art", max_length=10, choices=Art.choices, default=Art.SONSTIGES)
    raum = models.CharField("Raum oder Ort", max_length=80, blank=True,
                            help_text="Z. B. „Lager“ oder „Büro“; ordnet die Seite.")  # fmt: skip
    anzeigen = models.BooleanField("Auf der Seite zeigen", default=False)
    schaltbar = models.BooleanField(
        "Von bintafeln aus schaltbar", default=False,
        help_text="Nur Heizungen (wärmer, kälter, an, aus) und Licht oder Schalter (an, aus).",
    )  # fmt: skip
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)
    # Was Home Assistant zuletzt gemeldet hat – ändert sich laufend, deshalb nicht im Protokoll
    zustand = models.CharField(max_length=100, blank=True, editable=False)
    werte = models.JSONField(default=dict, blank=True, editable=False)  # ist, soll, einheit
    gemeldet_am = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Gerät"
        verbose_name_plural = "Geräte"
        ordering = ["raum", "reihenfolge", "name"]

    def __str__(self):
        return self.name

    @property
    def offen(self) -> bool:
        """Fenster oder Tür steht offen (Home Assistant meldet „on“ oder „open“)."""
        return self.art == self.Art.FENSTER and self.zustand in ("on", "open", "opening")

    @property
    def an(self) -> bool:
        return self.zustand not in ("off", "unavailable", "unknown", "", "closed")

    @property
    def unbekannt(self) -> bool:
        return self.zustand in ("unavailable", "unknown", "")


class Auftrag(models.Model):
    """Etwas, das Home Assistant schalten soll. Wartet, bis Home Assistant sich das nächste Mal
    meldet; wer es ausgelöst hat, steht dabei."""

    geraet = models.ForeignKey(Geraet, on_delete=models.CASCADE, related_name="auftraege")
    dienst = models.CharField(max_length=60)  # z. B. climate.set_temperature
    daten = models.JSONField(default=dict, blank=True)
    text = models.CharField(max_length=120)  # für Menschen: „Heizung Büro auf 21,5 °C“
    von = models.CharField(max_length=150)
    angelegt_am = models.DateTimeField(auto_now_add=True)
    abgeholt_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Schaltauftrag"
        verbose_name_plural = "Schaltaufträge"
        ordering = ["-angelegt_am", "-pk"]

    def __str__(self):
        return self.text


auditlog.register(GebaeudeEinstellungen, exclude_fields=["schluessel_hash", "letzter_kontakt"])
auditlog.register(Geraet, exclude_fields=["zustand", "werte", "gemeldet_am"])
auditlog.register(Auftrag)
