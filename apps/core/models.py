import datetime as dt
import uuid

from auditlog.registry import auditlog
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from apps.core.farben import STANDARDFARBE, farbtoene
from apps.core.feiertage import BUNDESLAENDER


class TafelEinstellungen(models.Model):
    """Stammdaten der Tafel. Jede Installation gehört zu genau einer Tafel (Singleton)."""

    EINZIGE_ID = 1

    name = models.CharField("Name der Tafel", max_length=200, blank=True)
    logo = models.ImageField(
        "Logo",
        upload_to="oeffentlich/logo/",
        blank=True,
        help_text="PNG, JPG oder WebP, höchstens 2 MB. Das Logo ist öffentlich abrufbar.",
    )
    app_symbol = models.ImageField(
        "App-Symbol",
        upload_to="oeffentlich/app/",
        blank=True,
        help_text="Quadratisches Bild für den Browser-Tab und den Startbildschirm von Handy und "
        "Tablet (PNG, JPG oder WebP, höchstens 2 MB, am besten mindestens 512 × 512 Pixel). Leer = "
        "das Symbol von bintafeln. Öffentlich abrufbar.",
    )
    farbe = models.CharField(
        "Farbe",
        max_length=7,
        default=STANDARDFARBE,
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Bitte eine Farbe wählen.")],
        help_text="Kopfzeile, Knöpfe und Links der ganzen Anwendung und des Antragsformulars. "
        "Voreingestellt ist Tafel-Orange.",
    )
    hintergrund_anmeldung = models.ImageField(
        "Hintergrundbild der Anmeldeseite", upload_to="oeffentlich/hintergrund/", blank=True,
        help_text="JPG, PNG oder WebP, höchstens 5 MB. Öffentlich abrufbar (auch vor der "
        "Anmeldung), also kein Bild mit Personen, die nicht zugestimmt haben.",
    )  # fmt: skip
    hintergrund = models.ImageField(
        "Hintergrundbild der übrigen Seiten", upload_to="oeffentlich/hintergrund/", blank=True,
        help_text="Leer = dasselbe Bild wie auf der Anmeldeseite.",
    )  # fmt: skip
    hintergrund_staerke = models.PositiveSmallIntegerField(
        "Stärke des Hintergrundbilds auf den übrigen Seiten (%)", default=15,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="0 = nicht sichtbar, 100 = volle Stärke. Die Inhalte stehen immer auf weißen "
        "Karten und bleiben lesbar.",
    )  # fmt: skip
    hintergrund_wechsel = models.PositiveSmallIntegerField(
        "Hintergrundbilder wechseln alle … Sekunden", default=60,
        validators=[MinValueValidator(10), MaxValueValidator(3600)],
        help_text="Gilt, wenn es mehrere Bilder gibt (unten „Weitere Bilder“): Sie blenden "
        "langsam ineinander über, beim nächsten Seitenaufruf geht es mit dem nächsten weiter.",
    )  # fmt: skip
    strasse = models.CharField("Straße und Hausnummer", max_length=200, blank=True)
    plz = models.CharField("PLZ", max_length=10, blank=True)
    ort = models.CharField("Ort", max_length=100, blank=True)
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    email = models.EmailField("E-Mail", blank=True)
    bundesland = models.CharField(
        "Bundesland",
        max_length=2,
        choices=BUNDESLAENDER,
        blank=True,
        help_text="Für die gesetzlichen Feiertage (Urlaub, Stundenkonto, Vorauszahlung).",
    )
    module = models.JSONField(
        "Eingeschaltete Module", default=list, blank=True,
        help_text="Kennungen der zuschaltbaren Module (ADR 0049), z. B. „aufruf“.",
    )  # fmt: skip
    papierkorb_tage = models.PositiveSmallIntegerField(
        "Papierkorb leeren nach", default=30,
        choices=[(30, "30 Tagen"), (60, "60 Tagen"), (90, "90 Tagen"), (365, "365 Tagen")],
        help_text="Gelöschte Daten liegen so lange im Papierkorb und lassen sich wiederherstellen; "
        "danach löscht bintafeln sie endgültig.",
    )  # fmt: skip
    geburtstage_startseite = models.BooleanField(
        "Nächste Geburtstage auf der Startseite", default=False,
        help_text="Zeigt den Berechtigten auf der Startseite die Geburtstage der Mitarbeitenden "
        "in den nächsten 14 Tagen.",
    )  # fmt: skip
    geburtstagsbrief = models.BooleanField(
        "Geburtstagsbrief auf der Startseite", default=True,
        help_text="Wer heute oder gestern Geburtstag hatte, bekommt auf der Startseite einen "
        "Glückwunsch als Brief. Wer das Recht „Geburtstagsbrief zu allen Mitarbeitenden“ hat, "
        "bekommt ihn zu allen Mitarbeitenden.",
    )  # fmt: skip
    installation = models.UUIDField(
        "Kennung dieser Installation", default=uuid.uuid4, editable=False
    )
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    # Update-Warnung (ADR 0084): für welches Sicherheitsupdate schon gemailt wurde und bis wann
    # der Hinweis auf neue Funktionen ausgeblendet ist
    update_gemeldet = models.CharField("Gemeldetes Sicherheitsupdate", max_length=200, blank=True)
    update_hinweis_bis = models.DateField("Hinweis auf neue Funktionen ausgeblendet bis",
                                          null=True, blank=True)  # fmt: skip
    # Automatisches Update (ADR 0043): Schalter und Uhrzeit. Ist es eingeschaltet, aktualisiert
    # bintafeln sich zur eingestellten Uhrzeit von selbst auf die neueste Version.
    # ``auto_update_zuletzt`` merkt den letzten Lauf-Tag, damit es je Tag nur einmal anläuft.
    auto_update = models.BooleanField("Automatisch aktualisieren", default=False)
    auto_update_zeit = models.TimeField("Uhrzeit fürs automatische Update", default=dt.time(3, 0))
    auto_update_zuletzt = models.DateField("Letzter automatischer Update-Lauf",
                                           null=True, blank=True, editable=False)  # fmt: skip

    # Rechtstexte der Tafel (ADR 0094): Datenschutz, Impressum, Einverständniserklärung als interner
    # Text (HTML möglich). Ist ein Text gesetzt, führt der Link im Antragsformular auf eine eigene
    # öffentliche Seite; sonst gilt der externe Link aus den Antrags-Einstellungen. Angezeigt wird
    # der Text immer über apps.core.html bereinigt (nh3, keine Skripte).
    RECHTSTEXTE = ("datenschutz", "impressum", "einverstaendnis")
    datenschutz_text = models.TextField("Datenschutzerklärung (Text, HTML möglich)", blank=True)
    impressum_text = models.TextField("Impressum (Text, HTML möglich)", blank=True)
    einverstaendnis_text = models.TextField(
        "Einverständniserklärung (Text, HTML möglich)", blank=True
    )

    class Meta:
        verbose_name = "Tafel-Einstellungen"
        verbose_name_plural = "Tafel-Einstellungen"

    def __str__(self):
        return self.name or "Tafel-Einstellungen"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Die Tafel-Einstellungen können nicht gelöscht werden.")

    @property
    def hintergrund_bild(self):
        """Bild der übrigen Seiten; ohne eigenes das der Anmeldeseite."""
        return self.hintergrund or self.hintergrund_anmeldung

    @property
    def anmeldung_bilder(self) -> list[str]:
        """Adressen der Hintergrundbilder der Anmeldeseite, in der Reihenfolge des Wechsels."""
        erstes = [self.hintergrund_anmeldung.url] if self.hintergrund_anmeldung else []
        return erstes + Hintergrundbild.adressen(Hintergrundbild.Bereich.ANMELDUNG)

    @property
    def seiten_bilder(self) -> list[str]:
        """Bilder der übrigen Seiten; ohne eigene die der Anmeldeseite."""
        erstes = [self.hintergrund.url] if self.hintergrund else []
        eigene = erstes + Hintergrundbild.adressen(Hintergrundbild.Bereich.SEITEN)
        return eigene or self.anmeldung_bilder

    @property
    def hintergrund_deckkraft(self) -> str:
        """Für CSS opacity, immer mit Punkt (unabhängig von der Sprache)."""
        return f"{self.hintergrund_staerke / 100:.2f}"

    @classmethod
    def laden(cls) -> "TafelEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    def farben(self) -> dict[str, str]:
        """Aus der einen Farbe abgeleitete Töne für die CSS-Variablen."""
        return farbtoene(self.farbe)

    @property
    def anschrift(self) -> str:
        ort = " ".join(teil for teil in (self.plz, self.ort) if teil)
        return ", ".join(teil for teil in (self.strasse, ort) if teil)


class Hintergrundbild(models.Model):
    """Weitere Hintergrundbilder; sie wechseln mit dem ersten aus den Tafel-Einstellungen ab."""

    class Bereich(models.TextChoices):
        ANMELDUNG = "anmeldung", "Anmeldeseite"
        SEITEN = "seiten", "übrige Seiten"

    bereich = models.CharField("Für", max_length=10, choices=Bereich.choices)
    bild = models.ImageField("Bild", upload_to="oeffentlich/hintergrund/")
    reihenfolge = models.PositiveIntegerField("Reihenfolge", default=0)

    class Meta:
        ordering = ["bereich", "reihenfolge", "pk"]
        verbose_name = "Hintergrundbild"
        verbose_name_plural = "Hintergrundbilder"

    def __str__(self):
        return f"Hintergrundbild ({self.get_bereich_display()})"

    @classmethod
    def adressen(cls, bereich: str) -> list[str]:
        return [h.bild.url for h in cls.objects.filter(bereich=bereich)]


class MailEmpfaenger(models.Model):
    """Wer eine Mail an eine Gruppe bekommt (ADR 0125): je Art die ausgewählten Konten. Ohne
    Eintrag oder ohne Auswahl gilt die Vorgabe der Art (meist: alle mit dem passenden Recht)."""

    art = models.CharField("Art", max_length=50, unique=True)
    personen = models.ManyToManyField("konten.Benutzer", blank=True, related_name="+",
                                      verbose_name="Empfänger")  # fmt: skip
    vorgabe = models.BooleanField(
        "Wie vorgesehen", default=True,
        help_text="Die Mail geht an die vorgesehenen Empfänger (z. B. alle mit dem passenden "
        "Recht), zusätzlich zu den ausgewählten Personen. Ohne beides bekommt sie niemand.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Mail-Empfänger"
        verbose_name_plural = "Mail-Empfänger"

    def __str__(self):
        return self.art


class BenachrichtigungsWahl(models.Model):
    """Wie oft eine Person eine Art von Benachrichtigung bekommt (ADR 0086); ohne Eintrag sofort."""

    benutzer = models.ForeignKey("konten.Benutzer", on_delete=models.CASCADE,
                                 related_name="benachrichtigungen")  # fmt: skip
    art = models.CharField("Art", max_length=50)
    haeufigkeit = models.CharField("Wie oft", max_length=20, default="sofort")

    class Meta:
        unique_together = [("benutzer", "art")]
        verbose_name = "Benachrichtigungs-Wahl"
        verbose_name_plural = "Benachrichtigungs-Wahlen"

    def __str__(self):
        return f"{self.benutzer}: {self.art} {self.haeufigkeit}"


class BenachrichtigungsZeit(models.Model):
    """Wann gesammelte Benachrichtigungen kommen: Uhrzeit (täglich) und Wochentag (wöchentlich)."""

    benutzer = models.OneToOneField("konten.Benutzer", on_delete=models.CASCADE,
                                    related_name="benachrichtigungszeit")  # fmt: skip
    uhrzeit = models.TimeField("Uhrzeit", default=dt.time(7, 0))
    wochentag = models.PositiveSmallIntegerField(
        "Wochentag", default=0, choices=[(0, "Montag"), (1, "Dienstag"), (2, "Mittwoch"),
                                         (3, "Donnerstag"), (4, "Freitag"), (5, "Samstag"),
                                         (6, "Sonntag")],
    )  # fmt: skip

    class Meta:
        verbose_name = "Zeit der Benachrichtigungen"
        verbose_name_plural = "Zeiten der Benachrichtigungen"

    def __str__(self):
        return f"{self.benutzer}: {self.uhrzeit:%H:%M}"

    @classmethod
    def fuer(cls, benutzer) -> "BenachrichtigungsZeit":
        return cls.objects.filter(benutzer=benutzer).first() or cls(benutzer=benutzer)


class Meldung(models.Model):
    """Gesammelte Benachrichtigung, die auf ihren Versand wartet; danach gelöscht."""

    benutzer = models.ForeignKey("konten.Benutzer", on_delete=models.CASCADE,
                                 related_name="wartende_meldungen")  # fmt: skip
    art = models.CharField("Art", max_length=50)
    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField("Text")
    schluessel = models.CharField("Bezug", max_length=100, blank=True)
    erstellt_am = models.DateTimeField("Erstellt am", auto_now_add=True)
    faellig_am = models.DateTimeField("Versand ab")

    class Meta:
        verbose_name = "wartende Benachrichtigung"
        verbose_name_plural = "wartende Benachrichtigungen"

    def __str__(self):
        return f"{self.art}: {self.betreff}"


class MailEinstellungen(models.Model):
    """Zugang zum Mailserver der Tafel (Singleton). Das Passwort liegt nur verschlüsselt vor."""

    EINZIGE_ID = 1

    class Verschluesselung(models.TextChoices):
        STARTTLS = "starttls", "STARTTLS (meist Port 587)"
        SSL = "ssl", "SSL/TLS (meist Port 465)"
        KEINE = "keine", "keine (nur im eigenen Netz)"

    server = models.CharField(
        "Mailserver (SMTP)", max_length=200, blank=True, help_text="Leer = keine Mails senden."
    )
    port = models.PositiveIntegerField("Port", default=587)
    verschluesselung = models.CharField(
        "Verschlüsselung",
        max_length=10,
        choices=Verschluesselung.choices,
        default=Verschluesselung.STARTTLS,
    )
    benutzer = models.CharField("Benutzername", max_length=200, blank=True)
    passwort_verschluesselt = models.TextField(blank=True, editable=False)
    absender = models.EmailField(
        "Absenderadresse", blank=True, help_text="Leer = E-Mail der Tafel aus den Einstellungen."
    )
    archiv_tage = models.PositiveSmallIntegerField(
        "Gesendete Mails aufbewahren (Tage)", default=90,
        validators=[MaxValueValidator(3650)],
        help_text="So lange stehen gesendete Mails unter „Gesendete Mails“ zum Nachlesen; danach "
        "werden sie automatisch gelöscht. 0 = nichts aufbewahren.",
    )  # fmt: skip
    # Kopie jeder gesendeten Mail im Ordner „Gesendet“ beim Anbieter (IMAP, ADR 0277). Benutzername
    # und Passwort sind dieselben wie beim Senden.
    gesendet_ablegen = models.BooleanField(
        "Kopie in den Ordner „Gesendet“ beim Anbieter ablegen", default=False,
        help_text="Dann stehen die Mails von bintafeln auch im Postfach der Tafel unter "
        "„Gesendet“. Mails mit Zugangsdaten werden nie abgelegt.",
    )  # fmt: skip
    imap_server = models.CharField(
        "Server zum Abholen (IMAP)", max_length=200, blank=True,
        help_text="Steht beim Mail-Anbieter unter dem Stichwort „IMAP“, meist „imap.…“.",
    )  # fmt: skip
    imap_port = models.PositiveIntegerField(
        "IMAP-Port", default=993,
        help_text="993 = verschlüsselt (SSL/TLS), 143 = mit STARTTLS.",
    )  # fmt: skip
    gesendet_ordner = models.CharField(
        "Ordner für gesendete Mails", max_length=200, blank=True,
        help_text="Leer = den Ordner nehmen, den der Anbieter als „Gesendet“ kennzeichnet. "
        "„Verbindung prüfen“ zeigt die Ordner des Postfachs.",
    )  # fmt: skip

    class Meta:
        verbose_name = "E-Mail-Einstellungen"
        verbose_name_plural = "E-Mail-Einstellungen"

    def __str__(self):
        return "E-Mail-Einstellungen"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "MailEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    @property
    def absenderadresse(self) -> str:
        return self.absender or TafelEinstellungen.laden().email

    @property
    def eingerichtet(self) -> bool:
        return bool(self.server and self.absenderadresse)


class GesendeteMail(models.Model):
    """Archiv der gesendeten Mails (ADR 0124): zum Nachlesen, für eine einstellbare Zeit. Anhänge
    nur mit Name und Größe; Mails mit Zugangsdaten ohne Inhalt. Nicht im Änderungsprotokoll,
    damit der Inhalt mit der Frist wirklich verschwindet – protokolliert wird nur der Abruf."""

    gesendet_am = models.DateTimeField("Gesendet am", auto_now_add=True, db_index=True)
    an = models.TextField("Empfänger")
    betreff = models.CharField("Betreff", max_length=300)
    art = models.CharField("Art", max_length=30, blank=True, db_index=True)
    text = models.TextField("Inhalt", blank=True)
    anhaenge = models.JSONField("Anhänge", default=list, blank=True)
    vertraulich = models.BooleanField(
        "Enthält Zugangsdaten", default=False,
        help_text="Der Inhalt wurde nicht gespeichert.",
    )  # fmt: skip
    fehler = models.CharField("Fehler", max_length=300, blank=True)
    ablage_fehler = models.CharField(
        "Nicht in „Gesendet“ abgelegt", max_length=300, blank=True,
        help_text="Die Mail ist verschickt; nur die Kopie beim Anbieter fehlt (ADR 0277).",
    )  # fmt: skip

    class Meta:
        verbose_name = "Gesendete Mail"
        verbose_name_plural = "Gesendete Mails"
        ordering = ["-gesendet_am", "-pk"]

    def __str__(self):
        return f"Mail „{self.betreff}“ an {self.an}"


class SicherungsAuftrag(models.Model):
    """Ein Auftrag für den Dienst "backup" (ADR 0042): wohin, wann, wie lange aufbewahren.

    Die Felder ab ``angefordert_am`` schreibt der Dienst selbst (Stand des letzten Laufs). Der
    Standard-Auftrag sichert in den Ordner aus BINTAFELN_SICHERUNG_PFAD; dorthin sichern auch
    „./betrieb sichern“ und das Update, und von dort stellt „./betrieb wiederherstellen“ her.
    """

    WOCHENTAGE = [("1", "Mo"), ("2", "Di"), ("3", "Mi"), ("4", "Do"), ("5", "Fr"), ("6", "Sa"),
                  ("7", "So")]  # fmt: skip

    name = models.CharField("Name", max_length=100)
    standard = models.BooleanField("Standard-Auftrag", default=False, editable=False)
    ziel = models.CharField(
        "Ziel", max_length=300, blank=True,
        help_text="Leer = Sicherungsordner des Servers; sonst ein Ordner unter /media oder /mnt.",
    )  # fmt: skip
    aktiv = models.BooleanField("Regelmäßig ausführen", default=True)
    wochentage = models.CharField("Wochentage", max_length=7, default="1234567")
    uhrzeit = models.TimeField("Uhrzeit")
    anzahl = models.PositiveSmallIntegerField(
        "Höchstens so viele Stände aufbewahren", null=True, blank=True
    )
    tage = models.PositiveSmallIntegerField("Stände höchstens so viele Tage aufbewahren",
                                            null=True, blank=True)  # fmt: skip
    angefordert_am = models.DateTimeField("Sofort-Sicherung angefordert am", null=True,
                                          blank=True)  # fmt: skip
    angefordert_von = models.CharField(max_length=150, blank=True)
    laeuft_seit = models.DateTimeField(null=True, blank=True, editable=False)
    geplant_am = models.DateField(null=True, blank=True, editable=False)
    letzter_versuch = models.DateTimeField(null=True, blank=True, editable=False)
    ergebnis = models.CharField(max_length=20, blank=True, editable=False)
    meldung = models.TextField(blank=True, editable=False)
    letzte_erfolgreiche = models.DateTimeField(null=True, blank=True, editable=False)
    staende = models.TextField(blank=True, editable=False)
    frei_bytes = models.BigIntegerField(null=True, blank=True, editable=False)
    gesamt_bytes = models.BigIntegerField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Sicherungsauftrag"
        verbose_name_plural = "Sicherungsaufträge"
        ordering = ["-standard", "name"]

    def __str__(self):
        return self.name

    @property
    def tage_namen(self) -> str:
        namen = [n for k, n in self.WOCHENTAGE if k in self.wochentage]
        if len(namen) == 7:
            return "täglich"
        if namen == ["Mo", "Di", "Mi", "Do", "Fr"]:
            return "Mo–Fr"
        return ", ".join(namen) or "nie"

    @property
    def staende_liste(self) -> list[tuple[str, int]]:
        """[(Name, Größe in Bytes)], neueste zuerst, wie der Dienst sie gemeldet hat."""
        ergebnis = []
        for zeile in self.staende.splitlines():
            name, _, kb = zeile.partition("|")
            if name:
                ergebnis.append((name, int(kb or 0) * 1024))
        return ergebnis


class SicherungsDienst(models.Model):
    """Lebenszeichen des Dienstes "backup" und die Ziele, die er sieht (eine Zeile, ADR 0042)."""

    EINZIGE_ID = 1
    letzter_kontakt = models.DateTimeField(null=True, blank=True)
    schluessel_ok = models.BooleanField(default=False)
    ziele = models.TextField(blank=True)

    class Meta:
        verbose_name = "Sicherungsdienst"
        verbose_name_plural = "Sicherungsdienst"

    def __str__(self):
        return "Sicherungsdienst"

    @classmethod
    def laden(cls):
        dienst, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return dienst

    def ziele_liste(self) -> list[tuple[str, int, int]]:
        """[(Pfad, frei, gesamt)] in Bytes."""
        ergebnis = []
        for zeile in self.ziele.splitlines():
            teile = zeile.split("|")
            if len(teile) == 3 and teile[0]:
                ergebnis.append((teile[0], int(teile[1] or 0) * 1024, int(teile[2] or 0) * 1024))
        return ergebnis


class Fernsicherung(models.Model):
    """Zugang zu einer Fernablage (rclone) für Sicherungen außer Haus (ADR 0106). Singleton; die
    Zugangsdaten liegen nur verschlüsselt vor. Für den Dienst „backup“ schreibt
    ``apps.core.fernsicherung`` sie entschlüsselt als rclone.conf in ein nur intern geteiltes
    Verzeichnis – der Dienst selbst (kein Django) kann das Geheimnis nicht entschlüsseln."""

    EINZIGE_ID = 1
    konfig_verschluesselt = models.TextField(blank=True, editable=False)
    # Optionaler privater SSH-Schlüssel für SFTP (statt Passwort), verschlüsselt. Der Dienst app
    # schreibt ihn entschlüsselt neben die rclone.conf; die Konfig verweist mit key_file darauf.
    schluessel_verschluesselt = models.TextField(blank=True, editable=False)
    # Ordner auf der Fernablage, in den die Sicherungen kommen (je Stand ein Unterordner)
    ordner = models.CharField("Ordner auf der Fernablage", max_length=200, default="bintafeln")

    class Meta:
        verbose_name = "Fernsicherung"
        verbose_name_plural = "Fernsicherung"

    def __str__(self):
        return "Fernsicherung"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "Fernsicherung":
        obj, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return obj

    @property
    def konfig(self) -> str:
        from apps.core import geheimnis

        if not self.konfig_verschluesselt:
            return ""
        return geheimnis.entschluesseln(self.konfig_verschluesselt) or ""

    def konfig_setzen(self, text: str) -> None:
        from apps.core import geheimnis

        self.konfig_verschluesselt = geheimnis.verschluesseln(text) if (text or "").strip() else ""

    @property
    def schluessel(self) -> str:
        from apps.core import geheimnis

        if not self.schluessel_verschluesselt:
            return ""
        return geheimnis.entschluesseln(self.schluessel_verschluesselt) or ""

    def schluessel_setzen(self, text: str) -> None:
        from apps.core import geheimnis

        self.schluessel_verschluesselt = (
            geheimnis.verschluesseln(text) if (text or "").strip() else ""
        )

    @property
    def eingerichtet(self) -> bool:
        return bool(self.konfig_verschluesselt)

    def remotes(self) -> list[str]:
        """Namen der in der rclone-Konfiguration definierten Fernablagen (z. B. ['fern'])."""
        import re

        return re.findall(r"(?m)^\[([^\]]+)\]", self.konfig)

    def ziel(self, name: str) -> str:
        """Ziel eines Sicherungsauftrags auf dieser Fernablage, z. B. „fern:bintafeln“."""
        return f"{name}:{self.ordner or 'bintafeln'}"


class FotoEinstellungen(models.Model):
    """Wie stark hochgeladene Fotos verkleinert werden (Singleton, ADR 0064): Quittungen,
    Dokumente, Belege, Führerscheinkopien, Anhänge von Anträgen. PDFs bleiben unverändert."""

    EINZIGE_ID = 1
    KANTEN = [(0, "nicht verkleinern (Original)"), (1000, "1000 Pixel – sehr klein"),
              (1280, "1280 Pixel – klein"), (1600, "1600 Pixel – gut lesbar (empfohlen)"),
              (2000, "2000 Pixel – groß"), (2560, "2560 Pixel – sehr groß")]  # fmt: skip

    kante = models.PositiveIntegerField(
        "Größe (längste Seite)", choices=KANTEN, default=1600,
        help_text="Handyfotos haben meist 4000 Pixel und 3–5 MB; mit 1600 Pixel sind Quittungen "
        "und Bescheide gut lesbar und etwa ein Zehntel so groß.",
    )  # fmt: skip
    qualitaet = models.PositiveSmallIntegerField(
        "Qualität (%)", default=75, validators=[MinValueValidator(40), MaxValueValidator(95)],
        help_text="Für JPEG und WebP. 75 ist ein guter Mittelweg; kleiner = kleinere Dateien, "
        "aber eher unscharf.",
    )  # fmt: skip
    graustufen = models.BooleanField(
        "In Graustufen speichern", default=False,
        help_text="Spart noch einmal Platz; Farben (z. B. Stempel) gehen verloren.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Foto-Einstellungen"
        verbose_name_plural = "Foto-Einstellungen"

    def __str__(self):
        return "Foto-Einstellungen"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "FotoEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


class SpeicherWarnung(models.Model):
    """Ab wann bintafeln warnt, dass die Festplatte des Servers voll wird (Singleton, ADR 0169).
    Logik in ``apps/core/speicherplatz.py``."""

    EINZIGE_ID = 1

    warnen_unter = models.PositiveSmallIntegerField(
        "Warnen unter (% frei)", default=20,
        validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text="Ist weniger frei, steht ein Hinweis auf der Startseite, und es geht einmal "
        "eine Mail an die unter „Mail-Empfänger“ gewählten Personen.",
    )  # fmt: skip
    dringend_unter = models.PositiveSmallIntegerField(
        "Dringend unter (% frei)", default=10,
        validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text="Ist weniger frei, wird der Hinweis rot, und es geht noch einmal eine Mail.",
    )  # fmt: skip
    # Stufe, zu der zuletzt eine Mail ging ("", "knapp", "dringend") – damit sie nur einmal kommt
    gemeldet = models.CharField(max_length=10, blank=True, editable=False)

    class Meta:
        verbose_name = "Speicher-Warnung"
        verbose_name_plural = "Speicher-Warnung"

    def __str__(self):
        return "Speicher-Warnung"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "SpeicherWarnung":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


auditlog.register(TafelEinstellungen, exclude_fields=["geaendert_am"])
auditlog.register(
    SicherungsAuftrag,
    include_fields=["name", "ziel", "aktiv", "wochentage", "uhrzeit", "anzahl", "tage",
                    "angefordert_am", "angefordert_von"],
)  # fmt: skip
# Das (verschlüsselte) Passwort gehört nicht ins Änderungsprotokoll.
auditlog.register(MailEinstellungen, exclude_fields=["passwort_verschluesselt"])
auditlog.register(FotoEinstellungen)
auditlog.register(SpeicherWarnung, exclude_fields=["gemeldet"])
auditlog.register(MailEmpfaenger, m2m_fields={"personen"})


class PapierkorbEintrag(models.Model):
    """Etwas Gelöschtes mit allem, was mit ihm gelöscht wurde (ADR 0073, ``apps.core.papierkorb``).

    Nicht im Änderungsprotokoll registriert: Das Löschen und Wiederherstellen der Daten selbst
    steht dort schon, und eine Kopie der Inhalte im Protokoll bliebe nach dem Leeren übrig."""

    art = models.CharField("Art", max_length=100)
    bezeichnung = models.CharField("Bezeichnung", max_length=300)
    recht = models.CharField("Recht", max_length=100, help_text="Wer es sehen und wiederherstellen "
                             "darf: dasselbe Recht wie zum Löschen.")  # fmt: skip
    kundennummer = models.CharField("Kundennummer", max_length=50, blank=True)
    stelle_id = models.IntegerField("Ausgabestelle", null=True, blank=True)
    geloescht_am = models.DateTimeField("Gelöscht am", auto_now_add=True)
    geloescht_von = models.CharField("Gelöscht von", max_length=150, blank=True)
    daten = models.JSONField("Daten", default=list)
    verweise = models.JSONField("Verweise", default=list, help_text="Felder anderer Datensätze, "
                                "die beim Löschen geleert wurden.")  # fmt: skip
    dateien = models.JSONField("Verschlüsselte Dateien", default=list)
    still = models.BooleanField(
        "Still", default=False,
        help_text="Zählt nicht als „neu im Papierkorb“ im Menü (z. B. Notizen).",
    )  # fmt: skip

    class Meta:
        verbose_name = "Eintrag im Papierkorb"
        verbose_name_plural = "Papierkorb"
        ordering = ["-geloescht_am", "-pk"]

    def __str__(self):
        return f"{self.art}: {self.bezeichnung}"


class VerzeichnisMeldung(models.Model):
    """Freiwillige Meldung dieser Installation im bintafeln-Verzeichnis (Singleton, ADR 0089).
    Gemeldet werden nur Name der Tafel, Kontakt-Mail und Version, nie Kunden- oder Personendaten."""

    EINZIGE_ID = 1

    aktiv = models.BooleanField("Diese Tafel im bintafeln-Verzeichnis melden", default=False)
    kontakt = models.EmailField(
        "Kontakt-Mail für Sicherheitshinweise", blank=True,
        help_text="Über diese Adresse erreicht der Herausgeber von bintafeln die Tafel, z. B. bei "
        "einer Sicherheitslücke. Leer = E-Mail der Tafel aus den Einstellungen.",
    )  # fmt: skip
    kennung = models.UUIDField(default=uuid.uuid4, editable=False)
    gemeldet_am = models.DateTimeField(null=True, blank=True, editable=False)
    gemeldete_version = models.CharField(max_length=50, blank=True, editable=False)
    fehler = models.CharField(max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "Meldung im bintafeln-Verzeichnis"
        verbose_name_plural = "Meldung im bintafeln-Verzeichnis"

    def __str__(self):
        return "Meldung im bintafeln-Verzeichnis"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "VerzeichnisMeldung":
        meldung, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return meldung


class VerzeichnisEintrag(models.Model):
    """Gemeldete Tafel; nur auf der Installation des Herausgebers (VERZEICHNIS_EMPFANG)."""

    kennung = models.UUIDField(unique=True)
    name = models.CharField("Tafel", max_length=200)
    kontakt = models.EmailField("Kontakt", blank=True)
    version = models.CharField("Version", max_length=50, blank=True)
    erste_meldung = models.DateTimeField("Erste Meldung", auto_now_add=True)
    letzte_meldung = models.DateTimeField("Letzte Meldung", default=timezone.now)

    class Meta:
        ordering = ["name"]
        verbose_name = "Eintrag im bintafeln-Verzeichnis"
        verbose_name_plural = "Einträge im bintafeln-Verzeichnis"

    def __str__(self):
        return self.name


class PushEinstellungen(models.Model):
    """Schlüssel der Tafel für Push-Nachrichten (VAPID, ADR 0134, 0158): einmal erzeugt,
    verschlüsselt gespeichert. Nur über ``apps.core.push``."""

    EINZIGE_ID = 1

    schluessel = models.TextField(blank=True, editable=False)

    class Meta:
        verbose_name = "Schlüssel für Push-Nachrichten"
        verbose_name_plural = "Schlüssel für Push-Nachrichten"

    def __str__(self):
        return "Schlüssel für Push-Nachrichten"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "PushEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


class PushAbo(models.Model):
    """Ein Gerät, auf dem jemand Nachrichten für das eigene Konto eingeschaltet hat (ADR 0158).
    Die Adresse beim Push-Dienst des Browsers; eingetragen und gelöscht nur auf „Mein Konto“."""

    benutzer = models.ForeignKey(
        "konten.Benutzer", on_delete=models.CASCADE, related_name="push_abos"
    )
    adresse = models.TextField("Push-Adresse", editable=False)
    p256dh = models.CharField(max_length=200, editable=False)
    auth = models.CharField(max_length=100, editable=False)
    geraet = models.CharField("Gerät", max_length=200, blank=True)
    angelegt_am = models.DateTimeField("Eingeschaltet am", auto_now_add=True)

    class Meta:
        ordering = ["-angelegt_am"]
        verbose_name = "Gerät mit Benachrichtigung"
        verbose_name_plural = "Geräte mit Benachrichtigung"

    def __str__(self):
        return f"{self.benutzer} – {self.geraet or 'Gerät'}"


class UebergabeNotiz(models.Model):
    """Was nur die Tafel selbst wissen kann und eine Nachfolge braucht (ADR 0213): wo der Server
    steht, wer welchen Zugang hat, wo die Schlüssel liegen. Der Text wird verschlüsselt
    gespeichert und steht als Teil C in der Betriebsanleitung – nie mit Passwörtern."""

    titel = models.CharField("Überschrift", max_length=120)
    text_verschluesselt = models.TextField(blank=True, editable=False)
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)
    geaendert_am = models.DateTimeField(auto_now=True)
    geaendert_von = models.CharField(max_length=150, blank=True, editable=False)

    class Meta:
        verbose_name = "Übergabe-Notiz"
        verbose_name_plural = "Übergabe-Notizen"
        ordering = ["reihenfolge", "titel"]

    def __str__(self):
        return self.titel

    @property
    def text(self) -> str:
        from apps.core import geheimnis

        return geheimnis.entschluesseln(self.text_verschluesselt) or ""

    @text.setter
    def text(self, wert: str) -> None:
        from apps.core import geheimnis

        self.text_verschluesselt = geheimnis.verschluesseln(wert) if wert else ""


auditlog.register(UebergabeNotiz, exclude_fields=["text_verschluesselt"])


class FormularDatei(models.Model):
    """Hochgeladenes Formular zum Herunterladen und Ausdrucken (ADR 0268), z. B. ein
    Aufnahmeantrag oder ein Fahrtenbuch-Vordruck. Liegt verschlüsselt unter MEDIA_ROOT/privat/."""

    ORDNER = "formulare"
    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)

    titel = models.CharField("Titel", max_length=200)
    beschreibung = models.CharField("Beschreibung", max_length=500, blank=True)
    gruppe = models.CharField(
        "Überschrift", max_length=100, blank=True,
        help_text="Formulare mit derselben Überschrift stehen zusammen, z. B. „Verein“ oder "
        "„Touren“. Leer = „Weitere Formulare“.",
    )  # fmt: skip
    rollen = models.ManyToManyField(
        "auth.Group", verbose_name="Herunterladen dürfen", blank=True, related_name="+",
        help_text="Nichts angehakt = alle, die Formulare ausdrucken dürfen; sonst nur, wer eine "
        "der Rollen hat. Admins sehen immer alle Formulare.",
    )  # fmt: skip
    datei = models.CharField(max_length=200, editable=False)
    dateiname = models.CharField("Dateiname", max_length=200, editable=False)
    typ = models.CharField(max_length=100, editable=False)
    groesse = models.PositiveIntegerField("Größe (Bytes)", default=0, editable=False)
    hochgeladen_am = models.DateTimeField("Hochgeladen am", default=timezone.now, editable=False)
    hochgeladen_von = models.CharField("Hochgeladen von", max_length=150, blank=True,
                                       editable=False)  # fmt: skip

    class Meta:
        verbose_name = "Formular (hochgeladen)"
        verbose_name_plural = "Formulare (hochgeladen)"
        ordering = ["gruppe", "titel"]

    def __str__(self):
        return self.titel


auditlog.register(FormularDatei, m2m_fields={"rollen"})


class BildschirmLink(models.Model):
    """Link, unter dem ein beliebiger Bildschirm eine Seite eines Moduls zeigt und der Person
    folgt, die steuert (ADR 0271), z. B. den Finanzbericht bei der Jahreshauptversammlung auf
    einem Fernseher. Ohne Anmeldung, nur mit dem Code im Link und nur bis ``bis``.
    Vorübergehend, nicht in der Datensicherung."""

    code = models.CharField("Code", max_length=12, unique=True)
    inhalt = models.CharField("Inhalt", max_length=80)  # Kennung eines Monitorinhalts
    titel = models.CharField("Titel", max_length=120)
    daten = models.JSONField(default=dict, blank=True)  # z. B. {"jahr": "2026"}
    von = models.ForeignKey("konten.Benutzer", null=True, blank=True,
                            on_delete=models.SET_NULL, related_name="+")  # fmt: skip
    beginn = models.DateTimeField("Beginn")
    bis = models.DateTimeField("Bis")
    folie = models.PositiveSmallIntegerField(default=0)
    schritt = models.PositiveSmallIntegerField(default=0)
    geaendert_am = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Link für einen anderen Bildschirm"
        verbose_name_plural = "Links für andere Bildschirme"

    def __str__(self):
        return f"{self.titel} auf einem anderen Bildschirm"

    @property
    def aktiv(self) -> bool:
        return self.bis > timezone.now()
