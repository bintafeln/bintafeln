"""Serienbriefe (Modul 5, ADR 0047): Vorlagen mit Platzhaltern und vermerkte Versände."""

from auditlog.registry import auditlog
from django.db import models

GEBURTSTAG, GEBURTSTAG_NACH = "geburtstag", "geburtstag_nach"
SPENDENDANK, SPENDENDANK_SACH = "spendendank", "spendendank_sach"
SPENDENDANK_MAIL = "spendendank_mail"  # eigener Text für den Versand per E-Mail (ADR 0284)
ANSCHRIFT = "anschrift"  # Spender ohne vollständige Anschrift um ihre Adresse bitten (ADR 0278)
EINLADUNG_JHV = "einladung_jhv"  # Einladung zur Jahreshauptversammlung mit Tagesordnung (ADR 0286)
VERWENDUNGEN = [
    (GEBURTSTAG, "Glückwunsch zum Geburtstag (E-Mail an Mitarbeitende)"),
    (GEBURTSTAG_NACH, "Glückwunsch nachträglich (E-Mail an Mitarbeitende)"),
    (SPENDENDANK, "Dank für eine Geldspende (beim Verschicken der Zuwendungsbestätigung)"),
    (SPENDENDANK_MAIL, "Dank für eine Geldspende per E-Mail (Bescheinigungen verschicken)"),
    (SPENDENDANK_SACH, "Dank für eine Sachspende (beim Verschicken der Zuwendungsbestätigung)"),
    (ANSCHRIFT, "Bitte um die Anschrift (E-Mail an Spender ohne vollständige Anschrift)"),
    (EINLADUNG_JHV, "Einladung zur Jahreshauptversammlung (mit der Tagesordnung)"),
]


class Vorlage(models.Model):
    name = models.CharField("Name", max_length=100, unique=True)
    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField(
        "Text",
        help_text="Gestalten wie in einem Schreibprogramm. Platzhalter aus der Liste "
        "„Platzhalter“ in den Text ziehen oder antippen (fügt sie an der Schreibmarke ein); "
        "im Reiter HTML stehen sie als {anrede}, {spendensumme} usw.",
    )
    briefkopf = models.BooleanField(
        "Briefkopf", default=True,
        help_text="Logo, Name, Anschrift und Kontakt der Tafel oben rechts (aus den "
        "Tafel-Einstellungen). Aus, wenn Sie auf eigenes Briefpapier drucken.",
    )  # fmt: skip
    fusszeile = models.TextField(
        "Fußzeile", blank=True,
        help_text="Steht unten auf jeder Seite des Briefs und unter jeder E-Mail, z. B. "
        "Bankverbindung, Vereinsregister, Vorstand. Leer = keine Fußzeile.",
    )  # fmt: skip
    freie_grafiken = models.JSONField(
        "Frei gesetzte Grafiken", default=list, blank=True,
        help_text="Grafiken an fester Stelle der Seite, z. B. Unterschriften (ADR 0166).",
    )  # fmt: skip
    verwendung = models.CharField(
        "Verwendung", max_length=20, blank=True, choices=VERWENDUNGEN,
        help_text="Mit „Glückwunsch zum Geburtstag“ bietet der Geburtstagsbrief diese Vorlage als "
        "E-Mail an das Geburtstagskind an; „nachträglich“ für alle, denen man erst nach dem Tag "
        "schreibt. Je Verwendung gilt eine Vorlage – die zuletzt gewählte.",
    )  # fmt: skip
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    class Meta:
        verbose_name = "Serienbrief-Vorlage"
        verbose_name_plural = "Serienbrief-Vorlagen"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.verwendung:  # je Verwendung nur eine Vorlage: die zuletzt gewählte
            Vorlage.objects.filter(verwendung=self.verwendung).exclude(pk=self.pk).update(
                verwendung=""
            )

    def duplizieren(self) -> "Vorlage":
        """Kopie als Grundlage für eine neue Vorlage: alles außer der Verwendung (die gilt je
        Verwendung nur für eine Vorlage), Name mit „(Kopie)“, bei Bedarf durchnummeriert."""
        name, n = f"{self.name} (Kopie)"[:100], 2
        while Vorlage.objects.filter(name=name).exists():
            name, n = f"{self.name} (Kopie {n})"[:100], n + 1
        return Vorlage.objects.create(
            name=name, betreff=self.betreff, text=self.text, briefkopf=self.briefkopf,
            fusszeile=self.fusszeile, freie_grafiken=list(self.freie_grafiken or []),
        )  # fmt: skip


class Versand(models.Model):
    """Ein Serienbrief-Versand. Hält die Vorlage fest, wie sie verschickt wurde (daraus jederzeit
    ein Beispiel mit erfundenem Empfänger); bei Briefen zusätzlich alle Briefe als PDF,
    verschlüsselt und nur so lange wie gesendete Mails (``MailEinstellungen.archiv_tage``)."""

    ORDNER = "serienbriefe"
    PRIVATDATEI = (ORDNER, "datei")
    DATEIEN_BEREICH = "Serienbriefe (verschickte Briefe)"

    class Art(models.TextChoices):
        BRIEF = "brief", "Briefe (PDF)"
        EMAIL = "email", "E-Mail"

    am = models.DateTimeField("Am", auto_now_add=True)
    von = models.CharField("Von", max_length=150)
    art = models.CharField("Art", max_length=10, choices=Art.choices)
    vorlage = models.CharField("Vorlage", max_length=100)
    betreff = models.CharField("Betreff", max_length=200)
    auswahl = models.CharField("Empfänger", max_length=300)
    anzahl = models.PositiveIntegerField("Anzahl")
    empfaenger = models.JSONField(
        "Empfänger-Schlüssel", default=list,
        help_text="a:<Adresse> bzw. k:<Kundennummer>; für die Auskunft, wer was bekommen hat.",
    )  # fmt: skip
    # Die Vorlage, wie sie verschickt wurde (ältere Versände: leer)
    text = models.TextField("Text", blank=True)
    fusszeile = models.TextField("Fußzeile", blank=True)
    briefkopf = models.BooleanField("Briefkopf", default=True)
    freie_grafiken = models.JSONField("Frei gesetzte Grafiken", default=list, blank=True)
    datei = models.CharField(max_length=100, blank=True, editable=False)
    # Unter welcher Art die einzelnen Mails im Archiv „Gesendete Mails“ stehen (``mail.ARTEN``)
    mail_art = models.CharField(max_length=20, default="serienbrief", editable=False)
    # Versände, die nach und nach hinausgehen, wachsen unter ihrer Kennung (``versand.eintragen``)
    kennung = models.CharField(max_length=60, blank=True, editable=False, db_index=True)

    class Meta:
        verbose_name = "Serienbrief-Versand"
        verbose_name_plural = "Serienbrief-Versände"
        ordering = ["-am"]

    def __str__(self):
        return f"{self.betreff} ({self.am:%d.%m.%Y})"


class Grafik(models.Model):
    """Bild für Vorlagen (Logo, Foto, Unterschrift …), ADR 0138. Beim Hochladen neu gespeichert
    (``grafiken.speichern()``): verkleinert und ohne Metadaten wie Ort oder Kamera."""

    name = models.CharField("Name", max_length=150)
    bild = models.ImageField("Bild", upload_to="serienbriefe/grafiken/")
    breite = models.PositiveIntegerField("Breite (Pixel)")
    hoehe = models.PositiveIntegerField("Höhe (Pixel)")
    hochgeladen_am = models.DateTimeField("Hochgeladen am", auto_now_add=True)
    hochgeladen_von = models.CharField("Hochgeladen von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Grafik für Serienbriefe"
        verbose_name_plural = "Grafiken für Serienbriefe"
        ordering = ["-hochgeladen_am"]

    def __str__(self):
        return self.name


auditlog.register(Vorlage, exclude_fields=["geaendert_am"])
