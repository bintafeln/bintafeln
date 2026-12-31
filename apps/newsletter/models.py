"""Empfängerliste des Newsletters (ADR 0292)."""

from auditlog.registry import auditlog
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Gruppen, nach denen sich die Liste filtern lässt; eine Adresse kann in mehreren stehen
GRUPPEN = (
    ("kunde", "Kunden"),
    ("spender", "Spender"),
    ("mitglied", "Mitglieder"),
    ("ehrenamt", "Ehrenamtliche"),
    ("selbst", "Selbst angemeldet"),
)


class Empfaenger(models.Model):
    """Eine E-Mail-Adresse, die den Newsletter bekommt – jede nur einmal, mit allen Gruppen, zu
    denen sie gehört. Eine eigene Liste: Wer hier abbestellt, bekommt weiter Serienbriefe,
    Bescheinigungen und Einladungen. Abbestellte bleiben stehen, damit das Einlesen sie nicht
    wieder einträgt."""

    class Stand(models.TextChoices):
        ANGEMELDET = "an", "angemeldet"
        ABBESTELLT = "ab", "abbestellt"

    email = models.EmailField("E-Mail", unique=True)
    name = models.CharField("Name", max_length=200, blank=True)
    kunde = models.BooleanField("Kunde", default=False)
    spender = models.BooleanField("Spender", default=False)
    mitglied = models.BooleanField("Mitglied", default=False)
    ehrenamt = models.BooleanField("Ehrenamtliche", default=False)
    selbst = models.BooleanField("Selbst angemeldet", default=False)
    sprache = models.CharField(
        "Zweite Sprache", max_length=10, blank=True,
        help_text="Kunden bekommen den Newsletter auf Deutsch und in dieser Sprache. "
        "Leer = nur Deutsch.",
    )  # fmt: skip
    stand = models.CharField("Stand", max_length=2, choices=Stand.choices, default=Stand.ANGEMELDET)
    angelegt_am = models.DateTimeField("In der Liste seit", auto_now_add=True)
    abbestellt_am = models.DateTimeField("Abbestellt am", null=True, blank=True)
    # „über den Link in der Mail“ oder der Name der Person, die es eingetragen hat
    abbestellt_durch = models.CharField("Abbestellt durch", max_length=150, blank=True)

    class Meta:
        verbose_name = "Newsletter-Empfänger"
        verbose_name_plural = "Newsletter-Empfänger"
        ordering = ["email"]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    @property
    def gruppen(self) -> list[str]:
        return [titel for feld, titel in GRUPPEN if getattr(self, feld)]

    @property
    def sprache_name(self) -> str:
        """Die zweite Sprache auf Deutsch („Ukrainisch“), leer = nur Deutsch."""
        from apps.antraege import sprachen

        if not self.sprache:
            return ""
        return getattr(sprachen.NACH_CODE.get(self.sprache), "deutsch", self.sprache)

    @property
    def angemeldet(self) -> bool:
        return self.stand == self.Stand.ANGEMELDET


auditlog.register(Empfaenger)


class Rundbrief(models.Model):
    """Ein Newsletter: erst Entwurf mit Vorschau, dann Versand in Portionen (ADR 0293)."""

    class Stand(models.TextChoices):
        ENTWURF = "entwurf", "Entwurf"
        LAEUFT = "laeuft", "wird gesendet"
        ANGEHALTEN = "angehalten", "angehalten"
        FERTIG = "fertig", "gesendet"

    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField("Text")  # bereinigtes HTML aus dem Editor
    # Schlüssel aus GRUPPEN; leer = alle Angemeldeten
    gruppen = models.JSONField("An diese Gruppen", default=list, blank=True)
    # einzelne Personen aus der Liste: sind welche gewählt, zählen die Gruppen nicht
    einzelne = models.ManyToManyField(Empfaenger, verbose_name="Nur an einzelne Empfänger",
                                      blank=True, related_name="+")  # fmt: skip
    # eigens gemerkt: Fällt die letzte gewählte Person weg (abbestellt, gelöscht), darf der
    # Newsletter nicht stattdessen an alle gehen
    an_einzelne = models.BooleanField(default=False, editable=False)
    # je Sprache {"betreff", "text", "abbestellen", "zu"}; „zu“ = Prüfwert des deutschen Textes
    uebersetzungen = models.JSONField(default=dict, blank=True, editable=False)
    je_stunde = models.PositiveIntegerField(
        "Höchstens … Mails je Stunde", default=100,
        validators=[MinValueValidator(12), MaxValueValidator(2000)],
        help_text="Viele Mail-Anbieter begrenzen, wie viele Mails ein Postfach je Stunde "
                  "verschicken darf.",
    )  # fmt: skip
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.ENTWURF)
    hinweis = models.CharField(max_length=300, blank=True, editable=False)
    # Adresse von bintafeln für den Link „Newsletter abbestellen“ (beim Senden festgehalten)
    basis = models.CharField(max_length=200, blank=True, editable=False)
    erstellt_von = models.CharField(max_length=150, blank=True, editable=False)
    erstellt_am = models.DateTimeField(auto_now_add=True)
    gesendet_ab = models.DateTimeField(null=True, blank=True, editable=False)
    # festgehalten, bevor die Zustellungen nach der Frist gelöscht werden
    anzahl_gesendet = models.PositiveIntegerField(null=True, blank=True, editable=False)
    anzahl_fehler = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Newsletter"
        verbose_name_plural = "Newsletter"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return self.betreff

    @property
    def entwurf(self) -> bool:
        return self.stand == self.Stand.ENTWURF

    @property
    def gruppen_text(self) -> str:
        if self.an_einzelne:
            n = self.einzelne.count()
            return f"{n} einzelne{'r' if n == 1 else ''} Empfänger"
        titel = dict(GRUPPEN)
        return ", ".join(titel[g] for g in self.gruppen if g in titel) or "alle Angemeldeten"


class Zustellung(models.Model):
    """Eine Mail eines Newsletters an eine Adresse. Vorübergehend: wird einige Wochen nach dem
    Versand gelöscht, die Zahlen bleiben am Newsletter."""

    class Stand(models.TextChoices):
        OFFEN = "offen", "offen"
        GESENDET = "gesendet", "gesendet"
        FEHLER = "fehler", "nicht gesendet"
        ENTFAELLT = "entfaellt", "inzwischen abbestellt"

    rundbrief = models.ForeignKey(Rundbrief, on_delete=models.CASCADE, related_name="zustellungen")
    empfaenger = models.ForeignKey(Empfaenger, null=True, on_delete=models.SET_NULL,
                                   related_name="zustellungen")  # fmt: skip
    email = models.EmailField()
    sprache = models.CharField(max_length=10, blank=True)
    stand = models.CharField(max_length=10, choices=Stand.choices, default=Stand.OFFEN)
    fehler = models.CharField(max_length=300, blank=True)
    gesendet_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["rundbrief", "stand"])]

    def __str__(self):
        return f"{self.email} ({self.get_stand_display()})"


auditlog.register(Rundbrief, exclude_fields=["uebersetzungen"])
