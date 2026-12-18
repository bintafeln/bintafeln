"""Spenden und Zuwendungsbestätigungen (Modul 5, ADR 0045)."""

import re
from decimal import Decimal

from auditlog.registry import auditlog
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

from apps.adressen.models import Adresse, als_spender_markieren

HINWEIS_OHNE_EMAIL = (
    "Übrigens: Zuwendungsbestätigungen können wir auch per E-Mail verschicken. Wenn Sie Ihre "
    "Bestätigung künftig auf diesem Weg erhalten möchten, teilen Sie uns bitte Ihre "
    "E-Mail-Adresse mit."
)


class SpendenEinstellungen(models.Model):
    """Angaben der Tafel für Zuwendungsbestätigungen (Singleton)."""

    class Grundlage(models.TextChoices):
        FREISTELLUNG = "freistellung", "Freistellungsbescheid"
        ANLAGE = "anlage", "Anlage zum Körperschaftsteuerbescheid"
        FESTSTELLUNG = "feststellung", "Feststellung nach § 60a AO (neu gegründet)"

    EINZIGE_ID = 1
    ORDNER = "stempel"
    PRIVATDATEI = (ORDNER, "stempel")
    koerperschaft = models.CharField(
        "Name der Körperschaft", max_length=200, blank=True,
        help_text="Leer = Name der Tafel aus den Einstellungen.",
    )  # fmt: skip
    anschrift = models.CharField("Anschrift der Körperschaft", max_length=300, blank=True,
                                 help_text="Leer = Anschrift der Tafel.")  # fmt: skip
    zwecke = models.TextField(
        "Steuerbegünstigte Zwecke", blank=True,
        help_text="Wörtlich wie im Bescheid, z. B. „mildtätige Zwecke im Sinne des § 53 AO“.",
    )  # fmt: skip
    grundlage = models.CharField(
        "Grundlage der Steuerbegünstigung",
        max_length=15,
        choices=Grundlage.choices,
        default=Grundlage.FREISTELLUNG,
    )
    finanzamt = models.CharField("Finanzamt", max_length=200, blank=True)
    steuernummer = models.CharField("Steuernummer", max_length=50, blank=True)
    bescheid_vom = models.DateField("Datum des Bescheids", null=True, blank=True)
    veranlagungszeitraum = models.CharField(
        "Veranlagungszeitraum", max_length=50, blank=True,
        help_text="Nur bei Freistellungsbescheid/Anlage, z. B. „2021 bis 2023“.",
    )  # fmt: skip
    mitgliedsbeitraege_abziehbar = models.BooleanField(
        "Mitgliedsbeiträge sind abziehbar", default=True,
        help_text="Bei mildtätigen Zwecken in der Regel ja (§ 10b Abs. 1 EStG). Im Zweifel "
        "Steuerberatung fragen.",
    )  # fmt: skip
    # Nicht mehr in Gebrauch (ADR 0136: auf der Bestätigung steht wie im Vordruck kein Name unter
    # der Unterschrift); die Spalte bleibt, damit kein gespeicherter Wert verloren geht.
    unterzeichnet_von = models.CharField(
        "Unterschrift: Name und Funktion", max_length=200, blank=True,
        help_text="Z. B. „Erika Muster, Kassenwartin“.",
    )  # fmt: skip
    ort = models.CharField("Ort für Ort und Datum", max_length=100, blank=True,
                           help_text="Leer = Ort der Tafel.")  # fmt: skip
    naechste_nummer = models.PositiveIntegerField("Nächste Bestätigungsnummer", default=1)
    stempel = models.CharField("Stempel", max_length=100, blank=True, editable=False)
    belege_hochladen = models.BooleanField(
        "Belege aus anderen Programmen hochladen", default=True,
        help_text="Für PDFs aus einem anderen Programm (z. B. WISO MeinVerein), die dem "
        "Dankesbrief beiliegen sollen. Ausschalten, wenn Zuwendungsbestätigungen und Dankesbriefe "
        "nur noch aus bintafeln kommen: Dann verschwinden Menüpunkt und Auswahl beim Dankesbrief; "
        "schon hochgeladene Belege bleiben, bis sie gelöscht werden.",
    )  # fmt: skip
    hinweis_ohne_email = models.TextField(
        "Hinweis im Brief an Spender ohne E-Mail-Adresse", blank=True, default=HINWEIS_OHNE_EMAIL,
        help_text="Diesen Text setzt der Platzhalter „Hinweis ohne E-Mail“ in Serienbriefe und "
        "Dankesbriefe ein, aber nur bei Empfängern, bei denen im Adressbuch keine E-Mail-Adresse "
        "steht. Bei allen anderen bleibt die Stelle leer. Leer = kein Hinweis.",
    )  # fmt: skip
    maschinell_angezeigt = models.BooleanField(
        "Maschinelle Erstellung dem Finanzamt angezeigt", default=False,
        help_text="Nur ankreuzen, wenn die Tafel dem Finanzamt angezeigt hat, dass sie "
        "Bestätigungen maschinell ohne eigenhändige Unterschrift erstellt (R 10b.1 Abs. 4 EStR). "
        "Dann steht ein Satz dazu unten auf jeder Bestätigung.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen für Spenden"
        verbose_name_plural = "Einstellungen für Spenden"

    def __str__(self):
        return "Einstellungen für Spenden"

    @classmethod
    def laden(cls):
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    def fehlende_angaben(self) -> list[str]:
        """Was für eine Zuwendungsbestätigung noch fehlt."""
        felder = [("zwecke", "steuerbegünstigte Zwecke"), ("finanzamt", "Finanzamt"),
                  ("steuernummer", "Steuernummer"),
                  ("bescheid_vom", "Datum des Bescheids")]  # fmt: skip
        if self.grundlage != self.Grundlage.FESTSTELLUNG:
            felder.append(("veranlagungszeitraum", "Veranlagungszeitraum"))
        return [name for feld, name in felder if not getattr(self, feld)]


class Zuwendungsbestaetigung(models.Model):
    class Art(models.TextChoices):
        GELD = "geld", "Geldzuwendung"
        SAMMEL = "sammel", "Sammelbestätigung über Geldzuwendungen"
        SACH = "sach", "Sachzuwendung"

    nummer = models.PositiveIntegerField("Nummer", unique=True)
    art = models.CharField("Art", max_length=10, choices=Art.choices)
    adresse = models.ForeignKey(Adresse, on_delete=models.PROTECT, related_name="bestaetigungen")
    ausgestellt_am = models.DateField("Ausgestellt am")
    betrag = models.DecimalField("Betrag", max_digits=12, decimal_places=2)
    ausgestellt_von = models.CharField("Ausgestellt von", max_length=150, blank=True)
    storniert_am = models.DateTimeField("Storniert am", null=True, blank=True)
    storniert_von = models.CharField("Storniert von", max_length=150, blank=True)
    # Verschickt über den Vorgang auf der Seite der Spende (ADR 0236)
    versandt_am = models.DateTimeField("Verschickt am", null=True, blank=True)
    versandt_weg = models.CharField(
        "Verschickt", max_length=10, blank=True,
        choices=[("email", "per E-Mail"), ("brief", "per Brief (ausgedruckt)")],
    )  # fmt: skip
    versandt_an = models.CharField("Verschickt an", max_length=254, blank=True)
    versandt_von = models.CharField("Verschickt von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Zuwendungsbestätigung"
        verbose_name_plural = "Zuwendungsbestätigungen"
        ordering = ["-nummer"]

    def __str__(self):
        return f"Zuwendungsbestätigung Nr. {self.nummer}"


class Spende(models.Model):
    class Art(models.TextChoices):
        GELD = "geld", "Geldspende"
        SACH = "sach", "Sachspende"

    class Fremdbeleg(models.TextChoices):
        """Für diese Spende gibt es schon einen Beleg aus einem anderen Programm, z. B.
        WISO MeinVerein (ADR 0128). So entsteht nie eine zweite Bestätigung für dieselbe Spende."""

        KEINER = "", "–"
        OFFEN = "offen", "Beleg aus anderem Programm, dort noch nicht versendet"
        VERSENDET = "versendet", "in anderem Programm bescheinigt und versendet"

    class Herkunft(models.TextChoices):
        PRIVAT = "privat", "Privatvermögen"
        BETRIEB = "betrieb", "Betriebsvermögen"
        UNBEKANNT = "unbekannt", "keine Angabe trotz Aufforderung"

    art = models.CharField("Art", max_length=5, choices=Art.choices, default=Art.GELD)
    adresse = models.ForeignKey(Adresse, on_delete=models.PROTECT, related_name="spenden",
                                verbose_name="Spender")  # fmt: skip
    datum = models.DateField("Datum der Zuwendung")
    betrag = models.DecimalField(
        "Betrag / Wert (Euro)", max_digits=12, decimal_places=2, null=True, blank=True,
        help_text="Bei Sachspenden der Wert; ohne Wert keine Zuwendungsbestätigung möglich.",
    )  # fmt: skip
    mitgliedsbeitrag = models.BooleanField("Mitgliedsbeitrag", default=False)
    zahlungsweg = models.CharField("Zahlungsweg", max_length=30, blank=True)
    verzicht_aufwand = models.BooleanField(
        "Verzicht auf Erstattung von Aufwendungen", default=False,
        help_text="„Aufwandsspende“, z. B. nicht abgerechnete Fahrtkosten.",
    )  # fmt: skip
    beschreibung = models.CharField(
        "Bezeichnung", max_length=300, blank=True,
        help_text="Bei Sachspenden: was genau, z. B. „12 Kisten Obst und Gemüse“, mit Zustand.",
    )  # fmt: skip
    menge = models.DecimalField("Menge", max_digits=10, decimal_places=2, null=True, blank=True)
    einheit = models.CharField("Einheit", max_length=30, blank=True)
    herkunft = models.CharField("Herkunft (Sachspende)", max_length=10,
                                choices=Herkunft.choices, blank=True)  # fmt: skip
    unterlagen = models.BooleanField(
        "Unterlagen zur Wertermittlung liegen vor", default=False,
        help_text="Z. B. Rechnung oder Gutachten (Sachspende).",
    )  # fmt: skip
    zweck = models.CharField("Zweck / Anmerkung", max_length=200, blank=True)
    belegnummer = models.CharField(
        "Belegnummer", max_length=50, blank=True,
        help_text="Z. B. die Nummer in WISO MeinVerein oder auf dem Kontoauszug. Beim Import wird "
        "eine Spende mit derselben Belegnummer nicht noch einmal angelegt.",
    )  # fmt: skip
    fremdbeleg = models.CharField(
        "Bescheinigung aus anderem Programm", max_length=10, choices=Fremdbeleg.choices,
        blank=True, editable=False,
        help_text="Gesetzt beim Einlesen von Belegen aus einem anderen Programm. „Versendet“: "
        "bintafeln stellt dafür keine eigene Bestätigung aus.",
    )  # fmt: skip
    # Von Hand gesetzt (ADR 0128, Nachtrag): Das Einlesen ändert den Vermerk dann nicht mehr
    fremdbeleg_von_hand = models.BooleanField(
        "Vermerk von Hand gesetzt", default=False, editable=False
    )
    # Von Hand vermerkt: Die Bescheinigung ist schon auf anderem Weg ausgestellt und verschickt
    # (z. B. von Hand geschrieben) – bintafeln stellt dann keine aus. Eigenes Feld, damit das
    # Einlesen von Belegen aus einem anderen Programm (``fremdbeleg``) davon unberührt bleibt.
    verschickt_von_hand = models.BooleanField(
        "Bescheinigung schon verschickt (von Hand vermerkt)", default=False, editable=False
    )
    # Der Spender möchte für diese eine Spende keine Bescheinigung (z. B. im Verwendungszweck
    # geschrieben). Von Hand gesetzt, nie automatisch; gilt nur für diese Spende.
    ohne_bescheinigung = models.BooleanField(
        "Keine Bescheinigung gewünscht", default=False, editable=False
    )
    anmerkung = models.TextField(
        "Anmerkung", blank=True, max_length=2000,
        help_text="Interne Notiz zu dieser Spende, z. B. eine Absprache mit dem Spender. Steht "
        "auf keiner Bestätigung und lässt sich auch nach dem Bestätigen noch ändern.",
    )  # fmt: skip
    bestaetigung = models.ForeignKey(
        Zuwendungsbestaetigung, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="spenden", editable=False,
    )  # fmt: skip
    eingetragen_von = models.CharField("Eingetragen von", max_length=150, blank=True)
    eingetragen_am = models.DateTimeField("Eingetragen am", auto_now_add=True)
    bedankt_am = models.DateField(
        "Dankesbrief am", null=True, blank=True, editable=False,
        help_text="Wird beim Erstellen der Dankesbriefe gesetzt (ADR 0056).",
    )  # fmt: skip

    class Meta:
        verbose_name = "Spende"
        verbose_name_plural = "Spenden"
        ordering = ["-datum", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["belegnummer"], condition=~models.Q(belegnummer=""),
                                    name="spende_belegnummer_eindeutig"),
        ]  # fmt: skip

    def __str__(self):
        return f"{self.get_art_display()} vom {self.datum:%d.%m.%Y}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Wer spendet, ist Spender – ein reiner Mitgliedsbeitrag macht niemanden dazu (ADR 0132)
        if self.adresse_id and not self.mitgliedsbeitrag:
            als_spender_markieren([self.adresse_id])

    def clean(self):
        if self.art == self.Art.GELD and not self.betrag:
            raise ValidationError({"betrag": "Bei einer Geldspende bitte den Betrag angeben."})
        if self.betrag is not None and self.betrag < 0:
            raise ValidationError({"betrag": "Der Betrag darf nicht negativ sein."})
        if self.art == self.Art.SACH and not self.beschreibung:
            raise ValidationError({"beschreibung": "Bitte angeben, was gespendet wurde."})

    @staticmethod
    def ohne_geld_q() -> models.Q:
        """Zu dieser Spende fließt nie Geld: Verzicht auf Erstattung von Aufwendungen oder
        Zahlungsweg „Kein Geldfluss“. Zu einem Kontoumsatz gehört sie deshalb nie."""
        from apps.core.auswahl import ZAHLUNGSWEG_OHNE_GELD

        return models.Q(verzicht_aufwand=True) | models.Q(zahlungsweg=ZAHLUNGSWEG_OHNE_GELD)

    @staticmethod
    def verschickt_q() -> models.Q:
        """Die Bescheinigung ist auf anderem Weg schon verschickt: in einem anderen Programm
        (ADR 0128) oder von Hand vermerkt. Dafür stellt bintafeln keine Bestätigung aus."""
        return models.Q(fremdbeleg=Spende.Fremdbeleg.VERSENDET) | models.Q(verschickt_von_hand=True)

    # „keine Spendenbescheinigung“, „ohne Quittung“, „Bestätigung nicht nötig“ … im Zweck oder in
    # der Anmerkung. Nur ein Hinweis in der Liste – markiert wird von Hand.
    KEINE_BESCHEINIGUNG_MUSTER = (
        r"(kein|keine|keinen|ohne)\W+(\w+\W+){0,2}\w*(bescheinigung|quittung|bestätigung|bestaetigung)"
        r"|\w*(bescheinigung|quittung|bestätigung|bestaetigung)\W+(\w+\W+){0,2}"
        r"(nicht|unnötig|unnoetig)"
    )

    @staticmethod
    def keine_bescheinigung_im_text_q() -> models.Q:
        muster = Spende.KEINE_BESCHEINIGUNG_MUSTER
        return models.Q(zweck__iregex=muster) | models.Q(anmerkung__iregex=muster)

    @property
    def keine_bescheinigung_im_text(self) -> bool:
        text = f"{self.zweck}\n{self.anmerkung}"
        return re.search(self.KEINE_BESCHEINIGUNG_MUSTER, text, re.IGNORECASE) is not None

    @property
    def anderswo_verschickt(self) -> bool:
        return self.fremdbeleg == self.Fremdbeleg.VERSENDET or self.verschickt_von_hand

    @property
    def bestaetigt(self) -> bool:
        """Gültig bestätigt; eine stornierte Bestätigung zählt nicht."""
        return self.bestaetigung_id is not None and self.bestaetigung.storniert_am is None


class SpendenBeleg(models.Model):
    """Beleg aus einem anderen Programm, z. B. eine Zuwendungsbestätigung aus WISO MeinVerein
    (ADR 0056). Verschlüsselt über ``apps.core.privatdateien``; liegt dem Dankesbrief bei."""

    ORDNER = "spendenbelege"
    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)

    adresse = models.ForeignKey(Adresse, on_delete=models.CASCADE, related_name="spendenbelege",
                                null=True, blank=True, verbose_name="Spender")  # fmt: skip
    spende = models.ForeignKey(Spende, on_delete=models.SET_NULL, related_name="belege",
                               null=True, blank=True)  # fmt: skip
    jahr = models.PositiveIntegerField("Jahr")
    dateiname = models.CharField("Dateiname", max_length=200)
    datei = models.CharField(max_length=100, editable=False)
    hochgeladen_am = models.DateTimeField("Hochgeladen am", auto_now_add=True)
    hochgeladen_von = models.CharField("Hochgeladen von", max_length=150, blank=True)
    beigelegt_am = models.DateField("Beigelegt am", null=True, blank=True)

    class Meta:
        verbose_name = "Spendenbeleg"
        verbose_name_plural = "Spendenbelege"
        ordering = ["-hochgeladen_am"]

    def __str__(self):
        return self.dateiname


def naechste_nummer() -> int:
    """Fortlaufende Bestätigungsnummer; nie doppelt (Zeile gesperrt)."""
    with transaction.atomic():
        e = SpendenEinstellungen.laden()
        e = SpendenEinstellungen.objects.select_for_update().get(pk=e.pk)
        hoechste = Zuwendungsbestaetigung.objects.aggregate(m=models.Max("nummer"))["m"] or 0
        nummer = max(e.naechste_nummer, hoechste + 1)
        e.naechste_nummer = nummer + 1
        e.save(update_fields=["naechste_nummer"])
        return nummer


def summe(spenden) -> Decimal:
    return spenden.aggregate(s=models.Sum("betrag"))["s"] or Decimal("0")


class Unterschrift(models.Model):
    """Eingescannte Unterschrift eines Kontos für Zuwendungsbestätigungen (ADR 0130), dazu Name
    und Funktion. Sie gehört nur zu diesem Konto: Niemand sonst sieht das Bild oder stellt damit
    Bestätigungen aus – auch kein Admin."""

    ORDNER = "unterschriften"
    PRIVATDATEI = (ORDNER, "bild")

    benutzer = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="spenden_unterschrift"
    )
    name_funktion = models.CharField(
        "Name und Funktion", max_length=200,
        help_text="Steht unter Ihrer Unterschrift, z. B. „Erika Muster, Kassenwartin“.",
    )  # fmt: skip
    bild = models.CharField(max_length=100, editable=False)
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    class Meta:
        verbose_name = "Unterschrift für Zuwendungsbestätigungen"
        verbose_name_plural = "Unterschriften für Zuwendungsbestätigungen"

    def __str__(self):
        return f"Unterschrift von {self.benutzer}"


class Ausfertigung(models.Model):
    """Das fertige PDF einer Zuwendungsbestätigung mit eingesetzter Unterschrift (ADR 0130).

    Es wird einmal erzeugt und dann nur noch ausgegeben, nie neu berechnet: So bleibt das
    unterschriebene Dokument, wie es war, und die Unterschrift selbst muss dafür nicht
    aufbewahrt werden. Stellt eine andere Person die Bestätigung mit ihrer Unterschrift neu aus,
    kommt eine weitere Ausfertigung dazu; die neueste gilt."""

    ORDNER = "zuwendungsbestaetigungen"
    PRIVATDATEI = (ORDNER, "datei")

    bestaetigung = models.ForeignKey(
        Zuwendungsbestaetigung, on_delete=models.CASCADE, related_name="ausfertigungen"
    )
    datei = models.CharField(max_length=100, editable=False)
    unterzeichner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )  # fmt: skip
    name_funktion = models.CharField("Unterzeichnet von", max_length=200)
    erstellt_am = models.DateTimeField("Erstellt am", auto_now_add=True)

    class Meta:
        verbose_name = "Ausfertigung einer Zuwendungsbestätigung"
        verbose_name_plural = "Ausfertigungen von Zuwendungsbestätigungen"
        ordering = ["-pk"]

    def __str__(self):
        return f"Nr. {self.bestaetigung.nummer}, unterzeichnet von {self.name_funktion}"


class AnschriftAnfrage(models.Model):
    """Ein Spender wurde per E-Mail um seine vollständige Anschrift gebeten (ADR 0278) – damit
    niemand versehentlich zweimal gefragt wird."""

    adresse = models.ForeignKey(Adresse, on_delete=models.CASCADE,
                                related_name="anschrift_anfragen")  # fmt: skip
    am = models.DateTimeField("Gefragt am", auto_now_add=True)
    an = models.CharField("An", max_length=254)
    von = models.CharField("Von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Bitte um die Anschrift"
        verbose_name_plural = "Bitten um die Anschrift"
        ordering = ["-am"]

    def __str__(self):
        return f"Anschrift erfragt am {self.am:%d.%m.%Y} ({self.an})"


auditlog.register(Spende)
auditlog.register(AnschriftAnfrage)
auditlog.register(Unterschrift, exclude_fields=["bild"])
auditlog.register(Ausfertigung, exclude_fields=["datei"])
auditlog.register(Zuwendungsbestaetigung)
auditlog.register(SpendenEinstellungen)
auditlog.register(SpendenBeleg, exclude_fields=["datei"])
