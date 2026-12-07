"""Kalender der Tafel (ADR 0250): eigene Kalender und Kalender auf einem CalDAV-Server (z. B. GMX).

Termine eines CalDAV-Kalenders sind ein Abbild des Servers: ``abgleich.abrufen()`` hält sie
gleich, Änderungen aus bintafeln gehen über ``abgleich.speichern()`` zuerst an den Server.
"""

from django.conf import settings
from django.contrib.auth.models import Group
from django.db import models


class Zugang(models.Model):
    """Ein Konto bei einem Kalender-Anbieter (GMX, Nextcloud …). Seine Kalender stehen als
    ``Kalender`` mit ``zugang``; welche bintafeln zeigt, entscheidet ``Kalender.zeigen``."""

    anbieter = models.CharField("Anbieter", max_length=20)
    server = models.CharField("Server", max_length=500)
    benutzer = models.CharField("Benutzername", max_length=200)
    passwort = models.TextField("Passwort (verschlüsselt)", blank=True)
    gesucht_am = models.DateTimeField("Kalender zuletzt gesucht", null=True, blank=True)
    fehler = models.TextField("Fehler bei der letzten Verbindung", blank=True)

    class Meta:
        verbose_name = "Kalender-Zugang"
        verbose_name_plural = "Kalender-Zugänge"
        ordering = ["anbieter", "benutzer"]

    def __str__(self):
        return f"{self.anbieter_name} – {self.benutzer}"

    @property
    def anbieter_name(self) -> str:
        from apps.core.auswahl import KALENDER_ANBIETER

        return next((a[1] for a in KALENDER_ANBIETER if a[0] == self.anbieter), self.anbieter)


# Wie reihe-0…7 in bintafeln.css
FARBEN = [("0", "Blau"), ("1", "Orange"), ("2", "Grün"), ("3", "Gelb"), ("4", "Rosa"),
          ("5", "Dunkelgrün"), ("6", "Violett"), ("7", "Rot")]  # fmt: skip


NICHT_GEFUNDEN = (
    "Diesen Kalender gibt es beim Anbieter nicht (mehr) – „Kalender neu suchen“ hat ihn nicht "
    "gefunden. Er ist abgeschaltet und lässt sich entfernen."
)


class Kalender(models.Model):
    name = models.CharField("Name", max_length=100, help_text="z. B. „Vorstand“")
    farbe = models.CharField("Farbe", max_length=1, choices=FARBEN, default="0")
    sehen = models.ManyToManyField(
        Group, blank=True, related_name="+", verbose_name="Wer sieht ihn",
        help_text="Rollen, die den Kalender sehen. Leer: alle mit dem Recht „Kalender sehen“.",
    )  # fmt: skip
    eintragen = models.ManyToManyField(
        Group, blank=True, related_name="+", verbose_name="Wer trägt ein",
        help_text="Rollen, die Termine eintragen, ändern und löschen. Wer Kalender einrichtet, "
        "darf das immer.",
    )  # fmt: skip
    zugang = models.ForeignKey(
        Zugang, on_delete=models.CASCADE, null=True, blank=True, related_name="kalender",
        verbose_name="Zugang", help_text="Leer: Kalender nur in bintafeln.",
    )  # fmt: skip
    caldav_adresse = models.CharField("Adresse des Kalenders (CalDAV)", max_length=500,
                                      blank=True)  # fmt: skip
    zeigen = models.BooleanField(
        "In bintafeln zeigen", default=True,
        help_text="Aus: bintafeln holt diesen Kalender des Zugangs nicht und zeigt ihn nicht.",
    )  # fmt: skip
    schreiben = models.BooleanField(
        "Änderungen an den Server schicken", default=False,
        help_text="Aus: bintafeln liest den Kalender nur. An: Termine lassen sich hier eintragen, "
        "ändern und löschen, und das geht an den Server.",
    )  # fmt: skip
    abgerufen_am = models.DateTimeField("Zuletzt abgerufen", null=True, blank=True)
    abruf_fehler = models.TextField("Fehler beim letzten Abruf", blank=True)

    class Meta:
        verbose_name = "Kalender"
        verbose_name_plural = "Kalender"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def verschwunden(self) -> bool:
        """Beim letzten Suchen nicht unter den Kalendern des Zugangs – lässt sich entfernen."""
        return bool(self.zugang_id) and self.abruf_fehler == NICHT_GEFUNDEN

    @property
    def ist_caldav(self) -> bool:
        return bool(self.zugang_id and self.caldav_adresse)

    @property
    def nur_lesen(self) -> bool:
        """Ein Kalender vom Server, an den bintafeln nichts schicken darf."""
        return self.ist_caldav and not self.schreiben


class Termin(models.Model):
    kalender = models.ForeignKey(Kalender, on_delete=models.CASCADE, related_name="termine")
    uid = models.CharField("Kennung", max_length=255)
    titel = models.CharField("Titel", max_length=255)
    beginn = models.DateTimeField("Beginn")
    ende = models.DateTimeField("Ende", help_text="Bei ganztägigen Terminen der Tag danach.")
    ganztags = models.BooleanField("Ganztägig", default=False)
    ort = models.CharField("Ort", max_length=255, blank=True)
    beschreibung = models.TextField("Beschreibung", blank=True)
    # Wiederholung wie im Kalenderformat (RRULE ohne „RRULE:“), Ausnahmen als örtliche Zeit
    # „JJJJ-MM-TTTHH:MM“; ein einzeln geänderter Termin einer Serie trägt abweichung_von
    wiederholung = models.CharField("Wiederholung", max_length=500, blank=True)
    ausnahmen = models.JSONField("Ausgelassene Termine", default=list, blank=True)
    abweichung_von = models.DateTimeField("Ersetzt den Termin der Serie vom", null=True,
                                          blank=True)  # fmt: skip
    # Nur bei CalDAV: Ort auf dem Server, Stand und der ganze Eintrag, damit beim Ändern
    # nichts verloren geht (z. B. Erinnerungen)
    href = models.CharField(max_length=500, blank=True)
    etag = models.CharField(max_length=255, blank=True)
    roh = models.TextField(blank=True)
    angelegt_von = models.CharField("Eingetragen von", max_length=150, blank=True)
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    class Meta:
        verbose_name = "Termin"
        verbose_name_plural = "Termine"
        ordering = ["beginn"]
        indexes = [models.Index(fields=["kalender", "uid"])]

    def __str__(self):
        return f"{self.titel} ({self.beginn:%d.%m.%Y})"


class KalenderAbo(models.Model):
    """Persönlicher Abo-Link für Handy oder Outlook (nur lesen). Gespeichert ist nur der
    Prüfwert des Schlüssels; den Link sieht man einmal beim Erzeugen."""

    benutzer = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                    related_name="kalender_abo")  # fmt: skip
    pruefwert = models.CharField(max_length=64, unique=True)
    angelegt_am = models.DateTimeField("Angelegt am", auto_now_add=True)
    abgerufen_am = models.DateTimeField("Zuletzt abgerufen", null=True, blank=True)

    class Meta:
        verbose_name = "Kalender-Abo"
        verbose_name_plural = "Kalender-Abos"

    def __str__(self):
        return f"Kalender-Abo von {self.benutzer}"
