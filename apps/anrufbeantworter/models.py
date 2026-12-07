"""Nachrichten vom Anrufbeantworter der Fritzbox, die Home Assistant schickt (ADR 0261)."""

from auditlog.registry import auditlog
from django.db import models

ORDNER = "anrufbeantworter"


class AnrufbeantworterEinstellungen(models.Model):
    """Verbindung zu Home Assistant und Aufbewahrung (Singleton). Der Schlüssel wird nur als
    Prüfwert gespeichert."""

    EINZIGE_ID = 1

    schluessel_hash = models.CharField(max_length=64, blank=True, editable=False)
    schluessel_vom = models.DateTimeField(null=True, blank=True, editable=False)
    letzter_kontakt = models.DateTimeField(null=True, blank=True, editable=False)
    aufbewahrung_tage = models.PositiveIntegerField(
        "Nachrichten aufbewahren (Tage)",
        default=90,
        help_text="Danach löscht bintafeln Aufnahme und Angaben von selbst – auch ungehörte. "
        "Gezählt wird ab dem Eingang auf dem Anrufbeantworter.",
    )

    class Meta:
        verbose_name = "Einstellungen Anrufbeantworter"

    def __str__(self):
        return "Einstellungen Anrufbeantworter"

    @classmethod
    def laden(cls):
        return cls.objects.get_or_create(pk=cls.EINZIGE_ID)[0]


class Nachricht(models.Model):
    """Eine Nachricht auf dem Anrufbeantworter. Die Aufnahme liegt verschlüsselt über
    ``apps.core.privatdateien``."""

    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)
    DATEIEN_BEREICH = "Anrufbeantworter"

    # Prüfwert aus Anrufbeantworter, Zeitpunkt und Rufnummer – derselbe Anruf kommt nie doppelt
    kennung = models.CharField(max_length=64, unique=True)
    anrufbeantworter = models.CharField("Anrufbeantworter", max_length=100, blank=True)
    nummer = models.CharField("Rufnummer", max_length=40, blank=True)
    name = models.CharField("Name aus dem Telefonbuch", max_length=100, blank=True)
    angerufen = models.CharField("angerufene Nummer", max_length=40, blank=True)
    empfangen_am = models.DateTimeField("eingegangen am", null=True, blank=True)
    dauer = models.CharField("Dauer", max_length=10, blank=True)
    datei = models.CharField(max_length=60, blank=True, editable=False)
    datei_typ = models.CharField(max_length=40, blank=True, editable=False)
    gemeldet_am = models.DateTimeField(auto_now_add=True)
    gehoert_am = models.DateTimeField("abgehört am", null=True, blank=True)

    class Meta:
        verbose_name = "Nachricht auf dem Anrufbeantworter"
        verbose_name_plural = "Nachrichten auf dem Anrufbeantworter"
        ordering = ["-empfangen_am", "-pk"]

    def __str__(self):
        wer = self.name or self.nummer or "unbekannt"
        wann = f"{self.empfangen_am:%d.%m.%Y %H:%M}" if self.empfangen_am else ""
        return f"{wer} {wann}".strip()

    @property
    def abspielbar(self) -> bool:
        return bool(self.datei) and self.datei_typ.startswith("audio/")


class Geloescht(models.Model):
    """Kennung einer gelöschten Nachricht: Die Fritzbox meldet sie weiter, bis sie auch dort
    gelöscht ist – sie soll dann nicht wieder erscheinen. Nur bis zum Ende der Aufbewahrung."""

    kennung = models.CharField(max_length=64, unique=True)
    empfangen_am = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.kennung


auditlog.register(
    AnrufbeantworterEinstellungen, exclude_fields=["schluessel_hash", "letzter_kontakt"]
)
