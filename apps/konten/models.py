from auditlog.registry import auditlog
from django.conf import settings
from django.contrib.auth.models import AbstractUser, Group
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice


class Benutzer(AbstractUser):
    """Eigenes Benutzermodell, damit spätere Erweiterungen ohne Umbau möglich sind.

    Mitarbeitende werden nie gelöscht, nur gesperrt (``is_active``), damit auch Jahre später
    nachvollziehbar bleibt, wer wann dabei war und was eingetragen hat (ADR 0015).
    """

    class Beschaeftigung(models.TextChoices):
        EHRENAMTLICH = "ehrenamtlich", "ehrenamtlich"
        FEST = "fest", "fest angestellt"

    beschaeftigung = models.CharField(
        "Beschäftigung",
        max_length=12,
        choices=Beschaeftigung.choices,
        default=Beschaeftigung.EHRENAMTLICH,
    )

    class Zeiterfassung(models.TextChoices):
        STANDARD = "", "wie in den Einstellungen der Tafel"
        AN = "an", "stempelt (immer)"
        AUS = "aus", "stempelt nicht"

    zeiterfassung = models.CharField(
        "Arbeitszeiterfassung",
        max_length=3,
        choices=Zeiterfassung.choices,
        blank=True,
        default="",
        help_text="Gilt für diese Person und geht der allgemeinen Einstellung vor.",
    )

    class ZeitGehen(models.TextChoices):
        RUHE = "ruhe", "„Gehen“ automatisch, wenn eine Weile keine Eingabe kommt"
        HAND = "hand", "„Gehen“ von Hand stempeln"

    # Automatische Arbeitszeiterfassung (ADR 0231): wie ein automatisch begonnener Tag endet
    zeit_gehen = models.CharField(
        "Gehen bei automatischem Kommen", max_length=4, choices=ZeitGehen.choices,
        default=ZeitGehen.RUHE,
    )  # fmt: skip
    # Steigt bei „Alle meine Arbeitsgeräte vergessen“: ältere Cookies gelten dann nicht mehr
    arbeitsplatz_stand = models.PositiveIntegerField("Stand der Arbeitsgeräte", default=0)

    class Darstellung(models.TextChoices):
        HELL = "hell", "Hell"
        DUNKEL = "dunkel", "Dunkel (Nachtmodus)"
        GERAET = "geraet", "Wie das Gerät"

    darstellung = models.CharField(
        "Darstellung", max_length=6, choices=Darstellung.choices, default=Darstellung.HELL,
        help_text="Helle oder dunkle Oberfläche; „Wie das Gerät“ folgt der Einstellung von "
        "Handy, Tablet oder PC.",
    )  # fmt: skip
    passwort_aendern = models.BooleanField(
        "Muss das Passwort bei der nächsten Anmeldung ändern", default=False
    )
    gesperrt_am = models.DateTimeField("Gesperrt am", null=True, blank=True)
    gesperrt_von = models.CharField("Gesperrt von", max_length=150, blank=True)
    # Nur den Online-Zugang sperren, ohne das Konto zu archivieren (ADR 0114): Die Person bleibt
    # aktiver Helfer, behält Rollen, Rechte und Passwort, kann sich aber vorübergehend nicht
    # anmelden. Getrennt von ``is_active`` (= gesperrt und im Archiv).
    zugang_gesperrt = models.BooleanField(
        "Online-Zugang gesperrt",
        default=False,
        help_text="An: Die Person kann sich vorübergehend nicht anmelden, bleibt aber aktiver "
        "Helfer (nicht im Archiv). Rollen, Rechte und Passwort bleiben erhalten.",
    )
    ausgabestellen = models.ManyToManyField(
        "kunden.Ausgabestelle",
        blank=True,
        related_name="mitarbeitende",
        verbose_name="Ausgabestellen",
        help_text="Wer einer Ausgabestelle zugeordnet ist, ruft nur deren Kunden auf – außer "
        "mit dem Recht „Kunden aller Ausgabestellen aufrufen“. Leer: alle Kunden.",
    )
    kundenliste_aus = models.JSONField(
        "In der Kundenliste ausgeblendete Spalten", default=list, blank=True,
        help_text="Jede Person wählt auf der Kundenliste selbst, welche Spalten sie sieht.",
    )  # fmt: skip
    antraege_liste_aus = models.JSONField(
        "In der Antragsliste ausgeblendete Spalten", default=list, blank=True,
        help_text="Jede Person wählt auf der Antragsliste selbst, welche Spalten sie sieht.",
    )  # fmt: skip
    listen_spalten_aus = models.JSONField(
        "In weiteren Listen ausgeblendete Spalten", default=dict, blank=True,
        help_text="Je Liste (Adressbuch, Mitglieder, Spenden …) die selbst ausgeblendeten Spalten.",
    )  # fmt: skip
    liste_zeilen = models.CharField(
        "Gewählte Zeilen je Seite", max_length=5, blank=True, default="",
        help_text="Wie viele Zeilen die Listen (Anträge, Kunden, Adressbuch …) je Seite zeigen; "
        "die zuletzt gewählte Zahl gilt beim nächsten Aufruf wieder. Leer = Vorgabe (25).",
    )  # fmt: skip
    listen_filter = models.JSONField(
        "Gemerkte Filter der Listen", default=dict, blank=True,
        help_text="Je Liste die zuletzt gewählten Filter; beim nächsten Aufruf wieder so, bis "
        "„Zurücksetzen“ sie entfernt.",
    )  # fmt: skip
    warteliste_ansicht = models.JSONField(
        "Gemerkte Warteliste-Ansicht", default=dict, blank=True,
        help_text="Persönliche Einstellungen der Warteliste (Sortierung, eingeklappte "
        "Kapazitätsübersicht); beim nächsten Aufruf wieder so.",
    )  # fmt: skip
    ausgabetage = models.CharField(
        "Ausgabetage", max_length=30, blank=True,
        help_text="An welchen Tagen die Person meist arbeitet; die Kundenliste startet mit diesem "
        "Tag.",
    )  # fmt: skip
    gewaehlte_stelle = models.ForeignKey(
        "kunden.Ausgabestelle", verbose_name="Gewählte Ausgabestelle", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        help_text="Ausgabestelle aus dem Auswahlfeld oben im Menü; gilt bis zur nächsten Wahl "
        "(ADR 0067).",
    )  # fmt: skip
    ansicht_stand = models.PositiveIntegerField(
        "Stand der persönlichen Ansicht", default=0,
        help_text="Steigt beim Zurücksetzen auf Werkseinstellungen; der Browser vergisst dann "
        "seine gemerkten Ansichten (z. B. eingefahrenes Menü).",
    )  # fmt: skip
    papierkorb_gesehen_am = models.DateTimeField(
        "Papierkorb zuletzt angesehen", null=True, blank=True,
        help_text="Die Zahl im Menü zählt nur, was danach in den Papierkorb kam (ADR 0073).",
    )  # fmt: skip
    # Konto einer Ausgabestelle für die Einlass-Tablets (ADR 0059): Anmeldung mit dem Namen der
    # Ausgabestelle und Passwort, ohne Zwei-Faktor, Abmeldung nach 30 Minuten ohne Eingabe.
    stelle = models.OneToOneField(
        "kunden.Ausgabestelle", verbose_name="Konto der Ausgabestelle", null=True, blank=True,
        on_delete=models.PROTECT, related_name="konto",
    )  # fmt: skip

    class Meta:
        verbose_name = "Benutzer"
        verbose_name_plural = "Benutzer"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Konto und Adresse gehören zusammen: Eine hier eingetragene E-Mail gilt auch im Adressbuch
        # (umgekehrt zieht ``Adresse.save()`` das Konto mit). Leer löscht dort nichts.
        felder = kwargs.get("update_fields")
        if self.email and self.stelle_id is None and (felder is None or "email" in felder):
            from apps.adressen.models import Adresse

            adresse = Adresse.objects.filter(konto=self).exclude(email=self.email).first()
            if adresse is not None:
                adresse.email = self.email
                adresse.save(update_fields=["email"])

    def __str__(self):
        return self.get_full_name() or self.username


class Stammdaten(models.Model):
    """Persönliche Angaben einer Mitarbeiterin oder eines Mitarbeiters (ADR 0017).

    Getrennt vom Konto, damit die Löschfrist nach dem Austritt sie leeren kann, während das
    Konto im Archiv nachvollziehbar bleibt.
    """

    benutzer = models.OneToOneField(
        Benutzer, on_delete=models.CASCADE, primary_key=True, related_name="stammdaten"
    )
    personalnummer = models.PositiveIntegerField(
        "Personalnummer",
        null=True,
        blank=True,
        unique=True,
        help_text="Feste Nummer des Mitarbeitenden; wird beim Anlegen automatisch fortlaufend "
        "vergeben. Eigener Nummernkreis – unabhängig von der Mitgliedsnummer.",
    )
    anrede = models.CharField("Anrede", max_length=30, blank=True)
    geburtsdatum = models.DateField("Geburtsdatum", null=True, blank=True)
    strasse = models.CharField("Straße und Hausnummer", max_length=200, blank=True)
    plz = models.CharField("PLZ", max_length=10, blank=True)
    ort = models.CharField("Ort", max_length=100, blank=True)
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    handy = models.CharField("Handy", max_length=50, blank=True)
    notfall_name = models.CharField("Notfallkontakt: Name", max_length=150, blank=True)
    notfall_telefon = models.CharField("Notfallkontakt: Telefon", max_length=50, blank=True)
    eintritt = models.DateField("Eintritt", null=True, blank=True)
    austritt = models.DateField("Austritt", null=True, blank=True)
    bemerkung = models.TextField("Anmerkung", blank=True)
    fs_klassen = models.CharField("Führerscheinklassen", max_length=100, blank=True)
    fs_gueltig_bis = models.DateField("Führerschein gültig bis", null=True, blank=True)
    fs_gesehen_am = models.DateField("Führerschein zuletzt gesehen am", null=True, blank=True)
    fs_gesehen_von = models.CharField("gesehen von", max_length=150, blank=True)
    ifsg_erstbelehrung_am = models.DateField("Erstbelehrung IfSG (§ 43) am", null=True, blank=True)
    ifsg_belehrung_am = models.DateField("Letzte Folgebelehrung IfSG am", null=True, blank=True)
    # Verschlüsselt unter MEDIA_ROOT/privat/; nur wenn die Tafel Kopien erlaubt (ADR 0017).
    fs_kopie_datei = models.CharField(max_length=200, blank=True, editable=False)
    fs_kopie_typ = models.CharField(max_length=100, blank=True, editable=False)
    fs_kopie_am = models.DateTimeField("Kopie hochgeladen am", null=True, blank=True)
    geleert_am = models.DateTimeField("Nach Löschfrist geleert am", null=True, blank=True)

    # Alle Dateien und Papierkorb (ADR 0073); Ordner wie apps.konten.personal.KOPIE_ORDNER
    PRIVATDATEI = ("fuehrerschein", "fs_kopie_datei")
    DATEIEN_BEREICH = "Führerscheinkopien"

    class Meta:
        verbose_name = "Stammdaten Mitarbeitende"
        verbose_name_plural = "Stammdaten Mitarbeitende"

    def __str__(self):
        return f"Stammdaten {self.benutzer}"

    @property
    def letzte_ifsg_belehrung(self):
        daten = [d for d in (self.ifsg_erstbelehrung_am, self.ifsg_belehrung_am) if d]
        return max(daten) if daten else None


class PersonalEinstellungen(models.Model):
    """Fristen rund um Mitarbeitende (Singleton)."""

    EINZIGE_ID = 1

    fs_pruefung_monate = models.PositiveSmallIntegerField(
        "Führerschein erneut ansehen nach … Monaten",
        default=0,
        validators=[MaxValueValidator(24)],
        help_text="0 = keine Wiedervorlage zum Führerschein (weder Ablauf noch Vorlegen).",
    )
    ifsg_wiederholung_monate = models.PositiveSmallIntegerField(
        "IfSG-Folgebelehrung alle … Monate",
        default=0,
        validators=[MaxValueValidator(60)],
        help_text="0 = keine Wiedervorlage zur Belehrung nach Infektionsschutzgesetz.",
    )
    vorlauf_tage = models.PositiveSmallIntegerField(
        "Wiedervorlage … Tage vorher anzeigen",
        default=14,
        validators=[MaxValueValidator(90)],
        help_text="0 = erst am Tag selbst.",
    )
    fs_kopie_erlaubt = models.BooleanField(
        "Kopie des Führerscheins speichern erlauben",
        default=False,
        help_text="In der Regel genügt der Vermerk „gesehen am / von“. Kopien werden "
        "verschlüsselt gespeichert, jeder Abruf wird protokolliert.",
    )
    urlaub_verfall_monat = models.PositiveSmallIntegerField(
        "Resturlaub verfällt im Folgejahr am … (Monat)",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    urlaub_verfall_tag = models.PositiveSmallIntegerField(
        "… (Tag)",
        default=31,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Vorgabe 31.03. Je Person und Jahr unter „Verträge & Zeiten“ änderbar.",
    )
    stammdaten_loeschen_jahre = models.PositiveSmallIntegerField(
        "Stammdaten … Jahre nach Austritt bzw. Sperre leeren",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text="Name, Rollen und Zeiträume bleiben im Archiv; Anschrift, Telefon, "
        "Notfallkontakt, Führerschein und Belehrungen werden geleert.",
    )
    naechste_personalnummer = models.PositiveIntegerField(
        "Nächste Personalnummer", default=1,
        help_text="Eigener Nummernkreis der Mitarbeitenden (unabhängig von den Mitgliedsnummern); "
        "beim Anlegen wird die nächste freie Nummer vergeben.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen Angestellte"
        verbose_name_plural = "Einstellungen Angestellte"

    def __str__(self):
        return "Einstellungen Angestellte"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "PersonalEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


auditlog.register(
    Benutzer,
    exclude_fields=[
        "password",
        "last_login",
        "kundenliste_aus",
        "antraege_liste_aus",
        "listen_spalten_aus",
        "listen_filter",
        "warteliste_ansicht",
    ],
    m2m_fields={"groups", "ausgabestellen"},
)


class Schulung(models.Model):
    benutzer = models.ForeignKey(Benutzer, on_delete=models.CASCADE, related_name="schulungen")
    thema = models.CharField("Thema", max_length=200)
    datum = models.DateField("Datum")
    gueltig_bis = models.DateField(
        "Gültig bis", null=True, blank=True, help_text="Leer = ohne Ablauf."
    )
    bemerkung = models.CharField("Anmerkung", max_length=200, blank=True)

    class Meta:
        verbose_name = "Schulung"
        verbose_name_plural = "Schulungen"
        ordering = ["-datum"]

    def __str__(self):
        return f"{self.thema} am {self.datum:%d.%m.%Y}"


class DokumentKategorie(models.Model):
    name = models.CharField("Name", max_length=100, unique=True)
    nur_personal = models.BooleanField(
        "Nur für Admin und Rolle Personalverwaltung sichtbar",
        default=False,
        help_text="Z. B. Arbeitsverträge oder Lohnunterlagen.",
    )

    class Meta:
        verbose_name = "Dokumentkategorie"
        verbose_name_plural = "Dokumentkategorien"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Dokument(models.Model):
    """Dokument zu einer Person, verschlüsselt unter MEDIA_ROOT/privat/ (ADR 0017)."""

    ORDNER = "mitarbeiter-dokumente"
    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)
    DATEIEN_BEREICH = "Dokumente zu Mitarbeitenden"

    benutzer = models.ForeignKey(Benutzer, on_delete=models.CASCADE, related_name="dokumente")
    kategorie = models.ForeignKey(
        DokumentKategorie, verbose_name="Kategorie", on_delete=models.PROTECT
    )
    titel = models.CharField("Titel", max_length=200)
    datum = models.DateField("Dokumentdatum", null=True, blank=True)
    datei = models.CharField(max_length=200, editable=False)
    typ = models.CharField(max_length=100, editable=False)
    hochgeladen_am = models.DateTimeField("Hochgeladen am", default=timezone.now)
    hochgeladen_von = models.CharField("Hochgeladen von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Dokument"
        verbose_name_plural = "Dokumente"
        ordering = ["-hochgeladen_am"]

    def __str__(self):
        return self.titel


class Rolle(models.Model):
    """Rechte und Pflichten einer Rolle (ADR 0033). Der Name ist der Name der Django-Gruppe."""

    gruppe = models.OneToOneField(Group, on_delete=models.CASCADE, related_name="rolle")
    beschreibung = models.CharField("Beschreibung", max_length=200, blank=True)
    rechte = models.JSONField("Rechte", default=list, blank=True)
    zwei_faktor_pflicht = models.BooleanField(
        "Zwei-Faktor-Anmeldung Pflicht",
        default=True,
        help_text="Wer diese Rolle hat, muss sich mit zweitem Faktor anmelden.",
    )
    braucht_belehrung = models.BooleanField(
        "Braucht Belehrung nach Infektionsschutzgesetz",
        default=False,
        help_text="Erinnerung an die Belehrung in den Stammdaten (z. B. Ausgabe, Fahrer).",
    )
    braucht_fuehrerschein = models.BooleanField(
        "Braucht Führerschein",
        default=False,
        help_text="Erinnerung an die Führerscheinkontrolle in den Stammdaten.",
    )
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=100)

    class Meta:
        verbose_name = "Rolle"
        verbose_name_plural = "Rollen"
        ordering = ["reihenfolge", "gruppe__name"]

    def __str__(self):
        return self.gruppe.name

    @property
    def name(self) -> str:
        return self.gruppe.name

    @property
    def ist_admin(self) -> bool:
        from apps.konten.rollen import ADMIN

        return self.gruppe.name == ADMIN


auditlog.register(Stammdaten, exclude_fields=["fs_kopie_datei"])
auditlog.register(DokumentKategorie)
auditlog.register(Dokument, exclude_fields=["datei"])
auditlog.register(Schulung)
auditlog.register(PersonalEinstellungen)
auditlog.register(Rolle)


@receiver(post_save, sender=Group)
def rolle_zur_gruppe(sender, instance, created, raw=False, **kwargs):
    """Jede Gruppe ist eine Rolle, auch wenn sie anders angelegt wurde (z. B. Django-Verwaltung).

    Nicht beim Einlesen von Rohdaten (Datensicherung): Dort kommt die Rolle aus der Datei."""
    if created and not raw:
        Rolle.objects.get_or_create(gruppe=instance, defaults={"zwei_faktor_pflicht": False})


# Nur, wer wann ein Gerät eingerichtet oder entfernt hat – nie Schlüssel oder Codes.
class AnmeldeEinstellungen(models.Model):
    """Einstellungen der Anmeldung (Singleton), z. B. vertraute Geräte bei Zwei-Faktor."""

    EINZIGE_ID = 1
    TAGE = [(0, "aus – immer Code eingeben"), (1, "1 Tag"), (7, "7 Tage"), (14, "14 Tage"),
            (30, "30 Tage"), (90, "90 Tage")]  # fmt: skip

    vertrauen_tage = models.PositiveSmallIntegerField(
        "Geräten vertrauen für", choices=TAGE, default=0,
        help_text="Wer bei der Anmeldung „Diesem Gerät vertrauen“ anhakt, braucht auf diesem "
        "Browser so lange keinen Zwei-Faktor-Code (das Passwort weiterhin). Gilt für alle Rollen.",
    )  # fmt: skip
    stellen_zwei_faktor = models.BooleanField(
        "Konten der Ausgabestellen dürfen Zwei-Faktor einrichten", default=False,
        help_text="Aus: Die Konten der Ausgabestellen sehen die Zwei-Faktor-Anmeldung nicht; beim "
        "Ausschalten werden dort eingerichtete Geräte entfernt (ADR 0059).",
    )  # fmt: skip
    ueberraschungen = models.BooleanField(
        "Kleine Überraschungen an Festtagen", default=True,
        help_text="Auf der Anmeldeseite fliegen zu Halloween Fledermäuse, zu Karneval "
        "Luftschlangen, zu Ostern hoppelt der Osterhase und zu Nikolaus und Weihnachten kommt der "
        "Nikolaus vorbei – einmal je Aufruf (ADR 0079). Im Advent steht auf manchen Seiten ein "
        "kleines Gesteck in der Ecke, zu Ostern ein Osterei (ADR 0260).",
    )  # fmt: skip
    schmuck_prozent = models.PositiveSmallIntegerField(
        "Festtags-Schmuck auf etwa … % der Seiten", default=25,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Wie oft das Gesteck im Advent bzw. das Osterei unten rechts erscheint: 25 = "
        "etwa auf jeder vierten Seite, 10 = etwa auf jeder zehnten, 100 = immer. Ganz aus über "
        "„Kleine Überraschungen an Festtagen“.",
    )  # fmt: skip
    fehlversuche = models.PositiveSmallIntegerField(
        "Sperre nach so vielen falschen Passwörtern", default=5,
        validators=[MinValueValidator(3), MaxValueValidator(50)],
        help_text="Nach so vielen falschen Passwörtern hintereinander ist der Benutzername "
        "vorübergehend gesperrt (Schutz vor Ausprobieren). Ein Admin kann die Sperre bei der "
        "Person sofort aufheben.",
    )  # fmt: skip
    sperre_minuten = models.PositiveSmallIntegerField(
        "Dauer der Sperre (Minuten)", default=15,
        validators=[MinValueValidator(1), MaxValueValidator(240)],
    )  # fmt: skip
    PROTOKOLL_TAGE = [(0, "aus – nicht protokollieren"), (30, "30 Tage"), (90, "90 Tage"),
                      (180, "180 Tage"), (365, "1 Jahr")]  # fmt: skip
    protokoll_tage = models.PositiveSmallIntegerField(
        "Anmeldeprotokoll aufbewahren", choices=PROTOKOLL_TAGE, default=90,
        help_text="So lange werden Anmeldungen (erfolgreiche und Fehlversuche, mit IP-Adresse und "
        "Browser/System) für die Sicherheit festgehalten; danach automatisch gelöscht. „Aus“ "
        "protokolliert nichts und löscht die vorhandenen Einträge.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Anmelde-Einstellungen"
        verbose_name_plural = "Anmelde-Einstellungen"

    def __str__(self):
        return "Anmelde-Einstellungen"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "AnmeldeEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


class VertrautesGeraet(models.Model):
    """Browser, auf dem bis ``gueltig_bis`` kein Zwei-Faktor-Code nötig ist.

    Gespeichert ist nur eine Prüfsumme des Merkmals im Browser-Cookie und ein Stand des
    Passworts: Nach einer Passwortänderung gilt das Gerät nicht mehr.
    """

    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="vertraute_geraete")  # fmt: skip
    pruefsumme = models.CharField(max_length=64, unique=True)
    passwort_stand = models.CharField(max_length=64)
    bezeichnung = models.CharField("Gerät", max_length=150, blank=True)
    angelegt_am = models.DateTimeField("Vertraut seit", default=timezone.now)
    gueltig_bis = models.DateTimeField("Gültig bis")
    zuletzt_am = models.DateTimeField("Zuletzt benutzt", null=True, blank=True)

    class Meta:
        verbose_name = "Vertrautes Gerät"
        verbose_name_plural = "Vertraute Geräte"
        ordering = ["-angelegt_am"]

    def __str__(self):
        return f"{self.bezeichnung or 'Gerät'} ({self.benutzer})"


class AnmeldeProtokoll(models.Model):
    """Protokoll der Anmeldungen – erfolgreiche und Fehlversuche – mit IP-Adresse und Browser/System
    (ADR 0117), für die IT-Sicherheit. Wird nach ``AnmeldeEinstellungen.protokoll_tage`` automatisch
    gelöscht und steht selbst nicht im Änderungsprotokoll."""

    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now, db_index=True)
    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="anmeldungen", verbose_name="Konto",
    )  # fmt: skip
    benutzername = models.CharField("Benutzername", max_length=150, blank=True)
    erfolg = models.BooleanField("Erfolgreich")
    grund = models.CharField("Hinweis", max_length=40, blank=True)
    ip = models.GenericIPAddressField("IP-Adresse", null=True, blank=True)
    browser = models.CharField("Browser/System", max_length=300, blank=True)

    class Meta:
        verbose_name = "Anmeldung"
        verbose_name_plural = "Anmeldeprotokoll"
        ordering = ["-zeitpunkt"]

    def __str__(self):
        return f"{self.benutzername or '?'} – {self.ergebnis} am {self.zeitpunkt:%d.%m.%Y %H:%M}"

    @property
    def ist_abmeldung(self) -> bool:
        return self.grund.startswith("Abmeldung")

    @property
    def ergebnis(self) -> str:
        """„angemeldet“, „abgemeldet“ (auch automatisch oder abgelaufen) oder „Fehlversuch“."""
        if self.ist_abmeldung:
            if "abgelaufen" in self.grund:
                return "abgemeldet (Sitzung abgelaufen)"
            return "abgemeldet (automatisch)" if "automatisch" in self.grund else "abgemeldet"
        return "angemeldet" if self.erfolg else "Fehlversuch"


class GeburtstagGruss(models.Model):
    """Merkt, dass ein Konto den Geburtstagsbrief zu einer Person an einem Tag bestätigt hat
    („Gratuliert“ bzw. „Danke!“, ADR 0170) – damit er nicht noch einmal aufgeht. Vorübergehend:
    nach 30 Tagen gelöscht (``geburtstage.fristen_anwenden``), nicht in der Datensicherung."""

    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="geburtstagsgruesse")  # fmt: skip
    adresse = models.ForeignKey("adressen.Adresse", on_delete=models.CASCADE, related_name="+")
    tag = models.DateField("Geburtstag am")
    am = models.DateTimeField("Bestätigt am", default=timezone.now)

    class Meta:
        verbose_name = "Geburtstagsgruß"
        verbose_name_plural = "Geburtstagsgrüße"
        constraints = [
            models.UniqueConstraint(
                fields=["benutzer", "adresse", "tag"], name="geburtstaggruss_einmal"
            )
        ]

    def __str__(self):
        return f"{self.benutzer} – {self.adresse} ({self.tag:%d.%m.%Y})"


class GeburtstagVormerkung(models.Model):
    """Vorbereitete Glückwunsch-Mail (ADR 0179): Betreff und Text stehen fest, der Server schickt
    sie am Geburtstag zur gewählten Uhrzeit (``geburtstagsmail.faellige_senden``). Danach wird die
    Vormerkung gelöscht; was gesendet wurde, steht in ``GeburtstagMail`` und im Mail-Archiv."""

    adresse = models.ForeignKey("adressen.Adresse", on_delete=models.CASCADE, related_name="+")
    tag = models.DateField("Geburtstag am")
    uhrzeit = models.TimeField("Senden um")
    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField("Text")
    vorlage = models.ForeignKey("serienbriefe.Vorlage", on_delete=models.SET_NULL, null=True,
                                blank=True, related_name="+")  # fmt: skip
    von = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                            blank=True, related_name="+")  # fmt: skip
    von_name = models.CharField("Vorgemerkt von", max_length=150)
    am = models.DateTimeField("Vorgemerkt am", default=timezone.now)
    fehler = models.CharField("Letzter Fehler beim Senden", max_length=300, blank=True)
    gemeldet = models.BooleanField("Scheitern gemeldet", default=False)

    class Meta:
        verbose_name = "Vorgemerkter Glückwunsch zum Geburtstag"
        verbose_name_plural = "Vorgemerkte Glückwünsche zum Geburtstag"
        ordering = ["tag", "uhrzeit"]
        constraints = [
            models.UniqueConstraint(fields=["adresse", "tag"], name="geburtstagvormerkung_einmal")
        ]

    def __str__(self):
        return f"{self.adresse} ({self.tag:%d.%m.%Y})"


class GeburtstagMail(models.Model):
    """Merkt, dass jemandem zum Geburtstag eine Glückwunsch-Mail geschickt wurde (ADR 0178) –
    damit es alle sehen, die gratulieren dürfen, und niemand doppelt schreibt. Vorübergehend wie
    ``GeburtstagGruss``; die Mail selbst steht im Mail-Archiv und bei den Serienbrief-Versänden."""

    adresse = models.ForeignKey("adressen.Adresse", on_delete=models.CASCADE, related_name="+")
    tag = models.DateField("Geburtstag am")
    am = models.DateTimeField("Gesendet am", default=timezone.now)
    von = models.CharField("Von", max_length=150)

    class Meta:
        verbose_name = "Glückwunsch-Mail zum Geburtstag"
        verbose_name_plural = "Glückwunsch-Mails zum Geburtstag"
        ordering = ["-am"]

    def __str__(self):
        return f"{self.adresse} ({self.tag:%d.%m.%Y})"


auditlog.register(AnmeldeEinstellungen)
auditlog.register(VertrautesGeraet, exclude_fields=["pruefsumme", "passwort_stand"])
auditlog.register(TOTPDevice, include_fields=["user", "name", "confirmed"])
auditlog.register(StaticDevice, include_fields=["user", "name", "confirmed"])
