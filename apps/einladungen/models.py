"""Einladungen zu einer Veranstaltung mit Zu- und Absage über den Link in der Mail (ADR 0298)."""

from auditlog.registry import auditlog
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Einladung(models.Model):
    """Eine Veranstaltung mit ihrem Einladungstext: erst Entwurf, dann Versand in Portionen."""

    class Stand(models.TextChoices):
        ENTWURF = "entwurf", "Entwurf"
        LAEUFT = "laeuft", "wird gesendet"
        ANGEHALTEN = "angehalten", "angehalten"
        FERTIG = "fertig", "gesendet"

    class Ansprache(models.TextChoices):
        SIE = "sie", "Sie"
        DU = "du", "Du"

    anlass = models.CharField(
        "Anlass", max_length=150, help_text="Zum Beispiel „Sommerfest für unsere Ehrenamtlichen“."
    )
    datum = models.DateField("Tag")
    beginn = models.TimeField("Beginn", null=True, blank=True)
    ende = models.TimeField("Ende", null=True, blank=True)
    ort = models.CharField("Ort", max_length=200, blank=True)
    antwort_bis = models.DateField(
        "Antwort bis", null=True, blank=True,
        help_text="Bis zu diesem Tag können die Gäste antworten und ihre Antwort ändern. "
                  "Leer = bis zum Tag der Veranstaltung.",
    )  # fmt: skip
    begleitung_max = models.PositiveSmallIntegerField(
        "Begleitpersonen je Gast, höchstens", default=0, validators=[MaxValueValidator(20)],
        help_text="0 = ohne Begleitung. Sonst fragt die Antwortseite, wie viele Personen "
                  "mitkommen.",
    )  # fmt: skip
    ansprache = models.CharField(
        "Gäste ansprechen mit", max_length=3, choices=Ansprache.choices, default=Ansprache.SIE,
        help_text="Gilt für die Anrede, die festen Sätze der Mail und die Antwortseite. Ihren "
                  "eigenen Text schreiben Sie selbst passend dazu.",
    )  # fmt: skip
    betreff = models.CharField("Betreff der Mail", max_length=200)
    text = models.TextField(
        "Text der Mail",
        help_text="Tag, Uhrzeit, Ort und die beiden Knöpfe „Ich komme“ und „Ich komme nicht“ "
                  "stehen von selbst unter dem Text.",
    )  # fmt: skip
    je_stunde = models.PositiveIntegerField(
        "Höchstens … Mails je Stunde", default=100,
        validators=[MinValueValidator(12), MaxValueValidator(2000)],
        help_text="Viele Mail-Anbieter begrenzen, wie viele Mails ein Postfach je Stunde "
                  "verschicken darf.",
    )  # fmt: skip
    loeschen_nach_tagen = models.PositiveIntegerField(
        "Gästeliste löschen nach … Tagen", default=90,
        validators=[MinValueValidator(1), MaxValueValidator(730)],
        help_text="So lange nach der Veranstaltung bleibt die Liste mit den Namen stehen. "
                  "Danach bleiben nur die Zahlen.",
    )  # fmt: skip
    am_monitor = models.BooleanField(
        "Auf dem Aushang-Monitor zeigen", default=False,
        help_text="Zeigt die Einladung mit den Namen, wer kommt und wer nicht, auf jedem Monitor "
                  "mit der Seite „Einladungen“ – ohne Anmeldung, also für alle im Raum sichtbar. "
                  "Kunden stehen dort nie mit Namen.",
    )  # fmt: skip
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.ENTWURF,
                             editable=False)  # fmt: skip
    hinweis = models.CharField(max_length=300, blank=True, editable=False)
    # Adresse von bintafeln für den Link zur Antwort (beim Senden festgehalten)
    basis = models.CharField(max_length=200, blank=True, editable=False)
    erstellt_von = models.CharField(max_length=150, blank=True, editable=False)
    erstellt_am = models.DateTimeField(auto_now_add=True)
    # Zahlen, festgehalten bevor die Gästeliste nach der Frist gelöscht wird
    ergebnis = models.JSONField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Einladung mit Antwort"
        verbose_name_plural = "Einladungen mit Antwort"
        ordering = ["-datum", "-pk"]

    def __str__(self):
        return f"{self.anlass} ({self.datum:%d.%m.%Y})"

    @property
    def entwurf(self) -> bool:
        return self.stand == self.Stand.ENTWURF

    @property
    def du(self) -> bool:
        return self.ansprache == self.Ansprache.DU

    @property
    def letzter_tag(self):
        """Bis wann (einschließlich) Gäste selbst antworten können."""
        return min(self.antwort_bis, self.datum) if self.antwort_bis else self.datum

    @property
    def vorbei(self) -> bool:
        return self.datum < timezone.localdate()

    @property
    def antwort_offen(self) -> bool:
        return self.letzter_tag >= timezone.localdate()

    @property
    def uhrzeit(self) -> str:
        if not self.beginn:
            return ""
        bis = f" bis {self.ende:%H:%M}" if self.ende else ""
        return f"{self.beginn:%H:%M}{bis} Uhr"


class Gast(models.Model):
    """Ein Gast mit seiner Antwort. Name und E-Mail stehen hier als Abschrift, damit die Liste
    auch dann stimmt, wenn sich das Adressbuch oder der Kundenstamm ändert."""

    class Antwort(models.TextChoices):
        OFFEN = "", "noch keine Antwort"
        JA = "ja", "kommt"
        NEIN = "nein", "kommt nicht"

    class Mail(models.TextChoices):
        KEINE = "", "nichts zu senden"
        EINLADUNG = "einladung", "Einladung wartet"
        ERINNERUNG = "erinnerung", "Erinnerung wartet"

    einladung = models.ForeignKey(Einladung, on_delete=models.CASCADE, related_name="gaeste")
    # Herkunft; beides leer = von Hand eingetragen
    adresse = models.ForeignKey("adressen.Adresse", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="einladungsgaeste",
                                editable=False)  # fmt: skip
    kundennummer = models.CharField(max_length=20, blank=True, editable=False)
    name = models.CharField("Name", max_length=200)
    email = models.EmailField("E-Mail", blank=True)
    # Platzhalter für den Text: anrede, anrede_du, vorname, nachname
    werte = models.JSONField(default=dict, blank=True, editable=False)
    antwort = models.CharField("Antwort", max_length=5, choices=Antwort.choices, blank=True,
                               default=Antwort.OFFEN)  # fmt: skip
    begleitung = models.PositiveSmallIntegerField("Begleitpersonen", default=0)
    nachricht = models.CharField("Nachricht", max_length=500, blank=True)
    geantwortet_am = models.DateTimeField(null=True, blank=True, editable=False)
    # „über den Link in der Mail“ oder der Name der Person, die es eingetragen hat
    geantwortet_durch = models.CharField(max_length=150, blank=True, editable=False)
    mail = models.CharField(max_length=10, choices=Mail.choices, blank=True, editable=False)
    eingeladen_am = models.DateTimeField(null=True, blank=True, editable=False)
    erinnert_am = models.DateTimeField(null=True, blank=True, editable=False)
    fehler = models.CharField(max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "Gast einer Einladung"
        verbose_name_plural = "Gäste einer Einladung"
        ordering = ["name", "pk"]
        indexes = [models.Index(fields=["einladung", "mail"])]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    @property
    def email_teile(self) -> list[str]:
        """Für schmale Spalten: Die Adresse bricht nur vor dem @ um."""
        return self.email.split("@") if self.email else []

    @property
    def personen(self) -> int:
        return 1 + self.begleitung if self.antwort == self.Antwort.JA else 0


auditlog.register(Einladung)
auditlog.register(Gast, exclude_fields=["mail", "werte"])
