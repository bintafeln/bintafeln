"""Empfängerliste des Newsletters (ADR 0292)."""

from auditlog.registry import auditlog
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
