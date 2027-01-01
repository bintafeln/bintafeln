"""Kontoumsätze der Tafel, abgeholt über den Dienst „bank“ (ADR 0186, 0187).

Der Bankzugang ist persönlich: Er gehört dem Konto, das ihn einrichtet. Nur dieses Konto sieht
ihn, wählt die Konten und stößt Abrufe an – auch kein Admin. Gespeichert werden nur die Konten,
die die Person für den Abruf gewählt hat; ihre übrigen Konten bei der Bank kennt bintafeln nicht.
Die Umsätze der gewählten Konten sehen alle mit dem Recht ``bank.umsaetze``.
"""

import secrets
from decimal import Decimal

from auditlog.registry import auditlog
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.auswahl import SPHAEREN


def neue_kennung() -> str:
    return secrets.token_hex(16)


class BankEinstellungen(models.Model):
    """Einstellungen des Moduls (Singleton)."""

    EINZIGE_ID = 1

    # Abrechnungen der Ausgabestellen, die nicht in einer Kasse gebucht werden sollen (ADR 0206)
    abrechnungen_ohne = models.JSONField(default=list, blank=True, editable=False)
    tage_zurueck = models.PositiveSmallIntegerField(
        "Tage zurück beim ersten Abruf", default=30,
        help_text="So weit reicht der erste Abruf eines Kontos zurück (die meisten Banken liefern "
        "höchstens 90 Tage ohne erneute Freigabe). Spätere Abrufe schließen an den letzten an.",
    )  # fmt: skip
    nachts_um = models.PositiveSmallIntegerField(
        "Automatischer Abruf ab (Uhr)", default=5,
        help_text="Ab dieser Stunde holt bintafeln einmal am Tag die Umsätze der Zugänge, bei "
        "denen der automatische Abruf eingeschaltet ist.",
    )  # fmt: skip
    nur_eingaenge = models.BooleanField(
        "Nur Eingänge speichern", default=False,
        help_text="Abbuchungen und Überweisungen der Tafel (z. B. Miete, Löhne, Lastschriften) "
        "werden dann gar nicht erst gespeichert. Ohne Haken (Vorgabe) stehen alle Buchungen da – "
        "nötig für Kategorien, Kontostand und die Verwaltung der Finanzen.",
    )  # fmt: skip
    BELEG_DPI = [(0, "nicht verkleinern"), (100, "klein (100 dpi)"), (150, "mittel (150 dpi)"),
                 (200, "fein (200 dpi)")]  # fmt: skip
    beleg_dpi = models.PositiveSmallIntegerField(
        "Eingescannte Rechnungen verkleinern auf", choices=BELEG_DPI, default=150,
        help_text="Gilt für hochgeladene PDFs, deren Seiten nur Bilder sind (Scans). Sie werden in "
        "dieser Auflösung neu gespeichert, wenn die Datei dadurch kleiner wird; das Original wird "
        "nicht aufbewahrt. PDFs mit echtem Text bleiben unverändert. Fotos werden nach den "
        "Foto-Einstellungen der Tafel verkleinert.",
    )  # fmt: skip
    eindeutige_automatisch = models.BooleanField(
        "Eindeutige Spenden beim Abruf von selbst übernehmen", default=False,
        help_text="Ein Eingang wird ohne Nachfrage zur Spende, wenn der Spender feststeht "
        "(Anschrift im Verwendungszweck, Konto oder Name passen auf genau eine Adresse) und es "
        "eine Spende "
        "ist („Spende“ im Verwendungszweck, oder die Adresse hat schon gespendet) und nichts "
        "dagegen spricht. Ohne Haken schlägt bintafeln diese Fälle nur vor.",
    )  # fmt: skip
    glaeubiger_id = models.CharField(
        "Gläubiger-Identifikationsnummer", max_length=35, blank=True,
        help_text="Für Lastschriften: die Gläubiger-ID der Tafel von der Bundesbank, z. B. "
        "DE98ZZZ09999999999.",
    )  # fmt: skip
    # Auf dieses Konto werden Lastschriften in der Regel eingezogen: beim Einreichen vorgewählt.
    # Festgelegt wird es dort, von der Person, der der Bankzugang gehört.
    lastschrift_konto = models.ForeignKey(
        "Bankkonto", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        editable=False, verbose_name="Standardkonto für Lastschriften",
    )  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen für Kontoumsätze"
        verbose_name_plural = "Einstellungen für Kontoumsätze"

    def __str__(self):
        return "Einstellungen für Kontoumsätze"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls):
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


class Bankzugang(models.Model):
    """Persönlicher Online-Banking-Zugang eines Kontos. Niemand sonst sieht ihn oder ruft damit
    ab – auch kein Admin."""

    class Stand(models.TextChoices):
        NEU = "neu", "noch nicht mit der Bank verbunden"
        VERFAHREN = "verfahren", "TAN-Verfahren wählen"
        KONTEN = "konten", "Konten wählen"
        FERTIG = "fertig", "eingerichtet"

    class Art(models.TextChoices):
        FINTS = "fints", "Online-Banking (FinTS)"
        PAYPAL = "paypal", "PayPal (Client-ID und Secret)"

    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bankzugaenge"
    )
    art = models.CharField("Art", max_length=8, choices=Art.choices, default=Art.FINTS,
                           editable=False)  # fmt: skip
    name = models.CharField(
        "Bezeichnung", max_length=80, help_text="Zum Wiedererkennen, z. B. der Name der Bank."
    )
    blz = models.CharField("Bankleitzahl", max_length=8, blank=True)
    adresse = models.URLField(
        "FinTS-Adresse der Bank", max_length=300, blank=True,
        help_text="Die „FinTS-/HBCI-Adresse (PIN/TAN)“; die Bank nennt sie auf ihren Seiten.",
    )  # fmt: skip
    # bei PayPal die Client-ID der App
    anmeldename = models.CharField("Anmeldename fürs Online-Banking", max_length=200)
    sandbox = models.BooleanField(
        "Sandbox (Testumgebung von PayPal)", default=False,
        help_text="Nur zum Ausprobieren mit Test-Zugangsdaten. Für das echte Konto aus lassen.",
    )  # fmt: skip
    kunde = models.CharField(
        "Kundennummer", max_length=64, blank=True, help_text="Nur, wenn die Bank eine verlangt."
    )
    # Name des Ordners im Dienst; zufällig, damit er nichts über die Person verrät
    kennung = models.CharField(max_length=64, unique=True, default=neue_kennung, editable=False)
    # die PIN; bei PayPal das Secret der App (immer gespeichert, sonst gäbe es keinen Abruf)
    pin_verschluesselt = models.TextField(blank=True, editable=False)
    verfahren = models.CharField("TAN-Verfahren", max_length=6, blank=True, editable=False)
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.NEU)
    naechtlich = models.BooleanField(
        "Jede Nacht automatisch abrufen", default=False,
        help_text="Nur möglich, wenn die PIN gespeichert ist.",
    )  # fmt: skip
    freigabe_noetig = models.BooleanField(default=False, editable=False)
    nachts_am = models.DateField(null=True, blank=True, editable=False)
    angelegt_am = models.DateTimeField("Angelegt am", auto_now_add=True)
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    class Meta:
        verbose_name = "Bankzugang"
        verbose_name_plural = "Bankzugänge"
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name

    @property
    def pin_gespeichert(self) -> bool:
        return bool(self.pin_verschluesselt)

    @property
    def paypal(self) -> bool:
        return self.art == self.Art.PAYPAL

    @property
    def eingerichtet(self) -> bool:
        return self.stand == self.Stand.FERTIG


class Bankkonto(models.Model):
    """Ein Konto, das die Person für den Abruf gewählt hat. Andere Konten desselben Zugangs
    werden nicht gespeichert. Ohne Zugang ist es ein Konto ohne Bank (z. B. die Barkasse,
    ADR 0204): Die Buchungen werden von Hand eingetragen oder aus einer Tabelle eingelesen."""

    zugang = models.ForeignKey(Bankzugang, null=True, blank=True, on_delete=models.CASCADE,
                               related_name="konten")  # fmt: skip
    # Kennung des Kontos im Dienst; leer bei einem Konto ohne Bank
    aq_id = models.CharField(max_length=9, blank=True, editable=False)
    iban = models.CharField("IBAN", max_length=34, blank=True)
    nummer = models.CharField("Kontonummer", max_length=34, blank=True)
    bezeichnung = models.CharField("Bezeichnung", max_length=80, blank=True)
    letzter_abruf = models.DateField("Letzter Abruf", null=True, blank=True)
    # Kontostand, wie ihn die Bank beim letzten Abruf gemeldet hat
    saldo = models.DecimalField("Kontostand laut Bank", max_digits=14, decimal_places=2,
                                null=True, blank=True, editable=False)  # fmt: skip
    saldo_am = models.DateField("Stand vom", null=True, blank=True, editable=False)
    # Liefert die Bank keinen Kontostand: ein von Hand eingetragener Stand, ab dem gerechnet wird
    stand_von_hand = models.DecimalField(
        "Kontostand", max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Stand laut Kontoauszug, in Euro.",
    )  # fmt: skip
    stand_von_hand_am = models.DateField(
        "Stand am Ende des Tages", null=True, blank=True,
        help_text="Buchungen nach diesem Tag rechnet bintafeln dazu.",
    )  # fmt: skip
    # Kassensturz bei einem Konto ohne Bank: der gezählte Bestand zum Vergleich mit dem errechneten
    gezaehlt = models.DecimalField("Gezählter Bestand", max_digits=14, decimal_places=2,
                                   null=True, blank=True, help_text="In Euro.")  # fmt: skip
    gezaehlt_am = models.DateField("Gezählt am Ende des Tages", null=True, blank=True)
    # Konto ohne Bank: Kategorie, die beim Eintragen einer Buchung schon gewählt ist (ADR 0210)
    standard_kategorie = models.ForeignKey(
        "Kategorie", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Kategorie neuer Buchungen",
        help_text="Steht beim Eintragen einer Buchung schon da, z. B. „Fahrgeld“, wenn das die "
        "meisten Buchungen sind. Für jede Buchung lässt sich eine andere wählen.",
    )  # fmt: skip
    # DATEV-Export (ADR 0242): Finanzkonto dieses Kontos im Kontenrahmen des Steuerbüros
    datev_konto = models.CharField("DATEV-Konto", max_length=8, blank=True)
    # Platz der Karte oben auf den Kontoumsätzen (Finanzen → Einstellungen → Kontoumsätze)
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)

    class Meta:
        verbose_name = "Bankkonto"
        verbose_name_plural = "Bankkonten"
        ordering = ["bezeichnung", "iban", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["zugang", "aq_id"], name="bank_konto_je_zugang"),
        ]

    def __str__(self):
        return self.bezeichnung or self.iban_kurz

    @property
    def ohne_bank(self) -> bool:
        return self.zugang_id is None

    @property
    def iban_kurz(self) -> str:
        """Für Listen: die letzten vier Stellen genügen zum Wiedererkennen."""
        wert = self.iban or self.nummer
        if not self.iban and not wert.isdigit():  # z. B. „PayPal“
            return wert
        return f"…{wert[-4:]}" if len(wert) > 4 else wert


class Kategorie(models.Model):
    """Wofür ein Kontoumsatz war (Einkäufe, Gehälter, Versicherung …), damit er sich leichter
    finden und zusammenzählen lässt (ADR 0195). Die Tafel legt ihre Kategorien selbst an."""

    name = models.CharField("Name", max_length=80, unique=True)
    aktiv = models.BooleanField("Aktiv", default=True,
                                help_text="Nicht aktive stehen nicht mehr zur Wahl.")  # fmt: skip
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)
    personen = models.BooleanField(
        "Wird Mitarbeitenden zugeordnet", default=False,
        help_text="Z. B. Gehälter, Sozialversicherung, Krankenversicherung: Umsätze dieser "
        "Kategorie lassen sich einer oder mehreren Personen mit Arbeitsvertrag zuordnen "
        "(Personalkosten).",
    )  # fmt: skip

    ober = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="unter",
        verbose_name="Unterkategorie von",
        help_text="Leer = eigene Kategorie. Eine Unterkategorie zählt beim Filtern nach der "
        "übergeordneten Kategorie mit (z. B. „PayPal-Gebühren“ unter „Bankgebühren“).",
    )  # fmt: skip
    # Kategorien, die bintafeln selbst setzt (z. B. PayPal-Gebühren), auch nach dem Umbenennen
    kennung = models.CharField(max_length=20, blank=True, editable=False)
    # DATEV-Export (ADR 0242): Gegenkonto und Sphäre; leer = wie die übergeordnete Kategorie
    datev_konto = models.CharField("DATEV-Konto", max_length=8, blank=True)
    sphaere = models.CharField("Sphäre", max_length=12, blank=True, choices=SPHAEREN)

    class Meta:
        verbose_name = "Kategorie der Kontoumsätze"
        verbose_name_plural = "Kategorien der Kontoumsätze"
        ordering = ["reihenfolge", "name"]

    def __str__(self):
        return self.voll

    @property
    def voll(self) -> str:
        """Mit der übergeordneten Kategorie davor: „Bankgebühren › PayPal-Gebühren“."""
        return f"{self.ober.name} › {self.name}" if self.ober_id else self.name


class Einlesung(models.Model):
    """Ein Einlesen von Umsätzen aus einer Datei (ADR 0264): als Ganzes rücknehmbar."""

    konto = models.ForeignKey(Bankkonto, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="einlesungen")  # fmt: skip
    konto_name = models.CharField("Konto", max_length=80, blank=True)
    datei = models.CharField("Datei", max_length=200, blank=True)
    am = models.DateTimeField("Eingelesen am", auto_now_add=True)
    von = models.CharField("Eingelesen von", max_length=150, blank=True)
    anzahl = models.PositiveIntegerField("Neue Umsätze", default=0)
    # der Bestand des Kontos davor, falls beim Einlesen ein neuer eingetragen wurde
    anfang_gesetzt = models.BooleanField(default=False)
    stand_vorher = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    stand_vorher_am = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "Einlesen aus Datei"
        verbose_name_plural = "Einlesen aus Datei"
        ordering = ["-am", "-pk"]

    def __str__(self):
        return f"{self.datei} ({self.konto_name})"


class Umsatz(models.Model):
    """Eine Buchung auf einem gewählten Konto. Bleibt bestehen, auch wenn der Zugang gelöscht
    wird – der Name des Kontos steht deshalb als Text dabei."""

    class Stand(models.TextChoices):
        OFFEN = "offen", "offen"
        UEBERGANGEN = "uebergangen", "keine Spende"
        SPENDE = "spende", "als Spende übernommen"

    konto = models.ForeignKey(
        Bankkonto, null=True, blank=True, on_delete=models.SET_NULL, related_name="umsaetze"
    )
    konto_name = models.CharField("Konto", max_length=80, blank=True)
    # Prüfsumme gegen doppeltes Einlesen (Konto, Tag, Betrag, Auftraggeber, Zweck, laufende Nummer)
    schluessel = models.CharField(max_length=64, unique=True, editable=False)
    datum = models.DateField("Datum", db_index=True)
    betrag = models.DecimalField("Betrag", max_digits=12, decimal_places=2)
    name = models.CharField("Auftraggeber / Empfänger", max_length=200, blank=True)
    iban = models.CharField("IBAN", max_length=34, blank=True, db_index=True)
    zweck = models.TextField("Verwendungszweck", blank=True)
    stand = models.CharField(
        "Stand", max_length=12, choices=Stand.choices, default=Stand.OFFEN, db_index=True
    )
    # Die Spende, die aus diesem Umsatz entstanden ist oder ihm zugeordnet wurde (ADR 0188)
    spende = models.ForeignKey(
        "spenden.Spende", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="kontoumsaetze", editable=False,
    )  # fmt: skip
    kategorie = models.ForeignKey(
        Kategorie, null=True, blank=True, on_delete=models.SET_NULL, related_name="umsaetze",
        verbose_name="Kategorie",
    )  # fmt: skip
    # E-Mail-Adresse der zahlenden Person, wenn der Dienst sie mitliefert (PayPal): Vorschlag
    # beim Anlegen eines neuen Spenders. Nicht Teil des Schlüssels, an dem ein Umsatz
    # wiedererkannt wird.
    email = models.CharField("E-Mail laut Zahlungsdienst", max_length=254, blank=True,
                             editable=False)  # fmt: skip
    # Gebühr zu einer anderen Buchung (PayPal, ADR 0209): steht in der Liste bei ihrer Zahlung
    gebuehr_zu = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="gebuehren",
        editable=False,
    )  # fmt: skip
    # Von bintafeln vorgeschlagen (gleiches Konto wie ein früherer Umsatz), nicht von Hand gewählt
    kategorie_gelernt = models.BooleanField(default=False, editable=False)
    bearbeitet_von = models.CharField("Bearbeitet von", max_length=150, blank=True)
    bearbeitet_am = models.DateTimeField("Bearbeitet am", null=True, blank=True)
    abgerufen_am = models.DateTimeField("Abgerufen am", auto_now_add=True)
    # von Hand eingetragen oder eingelesen (Konto ohne Bank): nur solche lassen sich ändern
    von_hand = models.BooleanField(default=False, editable=False)
    eingetragen_von = models.CharField("Eingetragen von", max_length=150, blank=True)
    # Geld zwischen eigenen Konten (z. B. Einzahlung der Barkasse aufs Bankkonto): weder Spende
    # noch Einnahme oder Ausgabe
    umbuchung = models.BooleanField("Umbuchung zwischen eigenen Konten", default=False)
    # Die andere Hälfte der Umbuchung im anderen eigenen Konto (beide verweisen aufeinander,
    # nur über apps/bank/umbuchungen.py). „Extern“: die Gegenbuchung liegt in keinem Konto, das
    # bintafeln führt – von Hand bestätigt, damit die Umbuchung nicht als „ohne Gegenbuchung“ gilt.
    gegenbuchung = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        editable=False,
    )  # fmt: skip
    gegenbuchung_extern = models.BooleanField(default=False, editable=False)
    # Von bintafeln erkannt: Gegenbuchung zu einer eigenen Zahlung beim Zahlungsdienst (PayPal holt
    # das Geld vom Bankkonto und bucht es als Eingang, ADR 0215). Gilt als Umbuchung, nie Spende.
    # Ebenso die Abbuchung dafür auf dem Bankkonto. Leer = nicht beurteilt, Nein = von Hand
    # zurückgenommen (wird dann nicht wieder erkannt).
    ausgleich = models.BooleanField(null=True, default=None, editable=False)
    # Die Zahlung, die dieser Eingang bei PayPal ausgleicht: Er steht in der Liste bei ihr, nicht
    # als eigene Zeile (wie die Gebühr). Nur über apps/bank/ausgleich.py.
    ausgleich_zu = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="ausgleiche",
        editable=False,
    )  # fmt: skip
    # Art der Buchung, wie der Zahlungsdienst sie nennt (PayPal: „T0300“) – Klartext dazu in
    # apps/bank/ausgleich.py; leer bei Banken und bei früher abgerufenen Umsätzen
    buchungsart = models.CharField(max_length=20, blank=True, editable=False)
    # Was der Zahlungsdienst sonst noch nennt (PayPal: „rechnung“, „bezug“, bei eigenen Zahlungen
    # „lieferung“ und „artikel“) – nie im Verwendungszweck, an dem ein Umsatz wiedererkannt wird
    angaben = models.JSONField(default=dict, blank=True, editable=False)
    # aus einer Datei eingelesen (ADR 0264); leer, sobald die Bank denselben Umsatz liefert
    einlesung = models.ForeignKey(Einlesung, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="umsaetze", editable=False)  # fmt: skip

    class Meta:
        verbose_name = "Kontoumsatz"
        verbose_name_plural = "Kontoumsätze"
        ordering = ["-datum", "-pk"]

    def __str__(self):
        return f"{self.datum:%d.%m.%Y} {self.betrag} {self.name}"

    @property
    def eingang(self) -> bool:
        return self.betrag > 0


class Sammelteil(models.Model):
    """Ein Teil einer Sammellastschrift: der Betrag, der auf einen Abo-Spender entfällt, und die
    Spende dazu (ADR 0192). Name und Betrag stehen als Text dabei, falls die Spende später
    gelöscht wird."""

    umsatz = models.ForeignKey(Umsatz, on_delete=models.CASCADE, related_name="teile")
    spende = models.ForeignKey(
        "spenden.Spende", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sammelteile",
    )  # fmt: skip
    # Die eingereichte Lastschrift dazu, wenn bintafeln sie selbst eingezogen hat (ADR 0199,
    # Schritt 3) – nur über apps/bank/lastschrift_eingang.py; leer bei Aufteilung nach Abos
    posten = models.OneToOneField(
        "bank.Lastschriftposten", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="teil", editable=False,
    )  # fmt: skip
    name = models.CharField("Spender", max_length=200)
    betrag = models.DecimalField("Betrag", max_digits=10, decimal_places=2)
    # False: Die Spende gab es schon (z. B. aus einem anderen Programm) und wurde nur zugeordnet
    angelegt = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Teil einer Sammellastschrift"
        verbose_name_plural = "Teile von Sammellastschriften"
        ordering = ["name", "pk"]

    def __str__(self):
        return f"{self.name}: {self.betrag}"


class Abruf(models.Model):
    """Ein Abruf: wer, wann, was kam heraus. Der laufende Abruf eines Zugangs ist der ohne
    ``beendet_am``."""

    class Stand(models.TextChoices):
        LAEUFT = "laeuft", "läuft"
        EINGELESEN = "eingelesen", "eingelesen"
        FREIGABE = "freigabe", "Freigabe nötig"
        FEHLER = "fehler", "fehlgeschlagen"
        ABGEBROCHEN = "abgebrochen", "abgebrochen"

    zugang = models.ForeignKey(
        Bankzugang, null=True, blank=True, on_delete=models.SET_NULL, related_name="abrufe"
    )
    zugang_name = models.CharField("Zugang", max_length=80, blank=True)
    wer = models.CharField("Abgerufen von", max_length=150, blank=True)
    allein = models.BooleanField("Automatisch", default=False)
    ab = models.DateField("Umsätze ab")
    gestartet_am = models.DateTimeField("Gestartet am", auto_now_add=True)
    beendet_am = models.DateTimeField("Beendet am", null=True, blank=True)
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.LAEUFT)
    neu = models.PositiveIntegerField("Neue Umsätze", default=0)
    doppelt = models.PositiveIntegerField("Schon vorhanden", default=0)
    meldung = models.TextField("Meldung", blank=True)

    class Meta:
        verbose_name = "Abruf der Kontoumsätze"
        verbose_name_plural = "Abrufe der Kontoumsätze"
        ordering = ["-gestartet_am", "-pk"]

    def __str__(self):
        return f"Abruf {self.gestartet_am:%d.%m.%Y %H:%M}"


class Lastschriftlauf(models.Model):
    """Eine Sammellastschrift (ADR 0199): mehrere Einzüge mit demselben Fälligkeitstag, über
    das Konto eines Bankzugangs eingereicht. Bleibt als Nachweis stehen."""

    class Stand(models.TextChoices):
        ENTWURF = "entwurf", "Entwurf"
        LAEUFT = "laeuft", "wird eingereicht"
        EINGEREICHT = "eingereicht", "bei der Bank eingereicht"
        FEHLER = "fehler", "fehlgeschlagen"

    erstellt_am = models.DateTimeField("Erstellt am", auto_now_add=True)
    erstellt_von = models.CharField("Erstellt von", max_length=150, blank=True)
    faellig_am = models.DateField("Fällig am")
    glaeubiger_id = models.CharField("Gläubiger-ID", max_length=35)
    zugang = models.ForeignKey(Bankzugang, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="lastschriftlaeufe")  # fmt: skip
    konto = models.ForeignKey(Bankkonto, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="lastschriftlaeufe")  # fmt: skip
    konto_name = models.CharField("Konto", max_length=80, blank=True)
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.ENTWURF)
    meldung = models.TextField("Meldung", blank=True)
    eingereicht_am = models.DateTimeField("Eingereicht am", null=True, blank=True)
    eingereicht_von = models.CharField("Eingereicht von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Lastschriftlauf"
        verbose_name_plural = "Lastschriftläufe"
        ordering = ["-erstellt_am", "-pk"]

    def __str__(self):
        return f"Lastschriften zum {self.faellig_am:%d.%m.%Y}"

    @property
    def summe(self):
        return sum((p.betrag for p in self.posten.all()), Decimal("0"))


class Lastschriftposten(models.Model):
    """Ein Einzug in einem Lastschriftlauf. Name, IBAN und Mandat stehen als Text dabei – so
    bleibt nachvollziehbar, was eingereicht wurde, auch wenn sich die Adresse später ändert."""

    class Folge(models.TextChoices):
        FOLGE = "following", "Folgelastschrift"
        ERSTE = "first", "Erstlastschrift"
        EINMAL = "once", "einmalige Lastschrift"

    lauf = models.ForeignKey(Lastschriftlauf, on_delete=models.CASCADE, related_name="posten")
    adresse = models.ForeignKey(
        "adressen.Adresse",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lastschriftposten",
    )
    name = models.CharField("Zahler", max_length=70)
    iban = models.CharField("IBAN", max_length=34)
    mandatsreferenz = models.CharField("Mandatsreferenz", max_length=35)
    mandat_datum = models.DateField("Mandat erteilt am")
    betrag = models.DecimalField("Betrag", max_digits=10, decimal_places=2)
    zweck = models.CharField("Verwendungszweck", max_length=140)
    folge = models.CharField("Art", max_length=10, choices=Folge.choices, default=Folge.FOLGE)

    class Meta:
        verbose_name = "Lastschrift"
        verbose_name_plural = "Lastschriften"
        ordering = ["name", "pk"]

    def __str__(self):
        return f"{self.name}: {self.betrag} €"


class Beleg(models.Model):
    """Rechnung oder Beleg zu einer Buchung (ADR 0205, 0273): Foto oder PDF, verschlüsselt über
    ``apps.core.privatdateien``. Ohne ``umsatz`` ist es eine hochgeladene Rechnung, die noch
    keiner Buchung zugeordnet ist (``apps/bank/rechnungen.py``)."""

    ORDNER = "bank_beleg"
    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)

    umsatz = models.ForeignKey(Umsatz, on_delete=models.CASCADE, related_name="belege",
                               null=True, blank=True)  # fmt: skip
    datei = models.CharField(max_length=100, editable=False)
    datei_typ = models.CharField(max_length=50, editable=False)
    dateiname = models.CharField("Dateiname", max_length=200, blank=True)
    groesse = models.PositiveIntegerField("Größe in Bytes", default=0, editable=False)
    groesse_vorher = models.PositiveIntegerField("Größe beim Hochladen", default=0, editable=False)
    hochgeladen_am = models.DateTimeField("Hochgeladen am", auto_now_add=True)
    hochgeladen_von_name = models.CharField("Hochgeladen von", max_length=150, blank=True)
    # woran sich die Buchung erkennen lässt (Nummern, Beträge, IBAN, Datum) – nie der Text der
    # Rechnung; ``apps/bank/rechnung_lesen.py``
    gelesen_am = models.DateTimeField("Gelesen am", null=True, blank=True, editable=False)
    erkannt = models.JSONField("Erkannte Merkmale", default=dict, blank=True, editable=False)

    class Meta:
        verbose_name = "Beleg zur Buchung"
        verbose_name_plural = "Belege zu Buchungen"
        ordering = ["hochgeladen_am", "pk"]

    def __str__(self):
        if self.umsatz_id:
            return f"Beleg vom {self.umsatz.datum:%d.%m.%Y}"
        return f"Rechnung {self.dateiname or self.pk} (nicht zugeordnet)"

    @property
    def endung(self) -> str:
        return {"application/pdf": "pdf", "image/png": "png", "image/webp": "webp"}.get(
            self.datei_typ, "jpg"
        )


auditlog.register(Lastschriftlauf)
auditlog.register(Lastschriftposten)
auditlog.register(BankEinstellungen)
auditlog.register(Bankzugang, exclude_fields=["pin_verschluesselt", "kennung"])
auditlog.register(Bankkonto)
auditlog.register(Umsatz)
auditlog.register(Einlesung)
auditlog.register(Kategorie)
auditlog.register(Beleg)


class Personalposten(models.Model):
    """Teil eines Kontoumsatzes, der einer Person mit Arbeitsvertrag zugeordnet ist (Gehalt,
    Krankenkasse …, ADR 0201). Der Betrag hat das Vorzeichen des Umsatzes; alle Posten eines
    Umsatzes ergeben zusammen genau seinen Betrag."""

    umsatz = models.ForeignKey(Umsatz, on_delete=models.CASCADE, related_name="personalposten")
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                               related_name="personalposten")  # fmt: skip
    betrag = models.DecimalField("Betrag", max_digits=12, decimal_places=2)
    zugeordnet_von = models.CharField("Zugeordnet von", max_length=150, blank=True)
    zugeordnet_am = models.DateTimeField("Zugeordnet am", auto_now_add=True)

    class Meta:
        verbose_name = "Personalkosten-Posten"
        verbose_name_plural = "Personalkosten-Posten"
        ordering = ["umsatz", "pk"]

    def __str__(self):
        return f"{self.person} {self.betrag}"


auditlog.register(Personalposten)


class Kategorieteil(models.Model):
    """Teil eines Kontoumsatzes, der zu einer eigenen Kategorie gehört – eine Rechnung über
    Lebensmittel und Reinigungsmittel, ein Einkauf für zwei Zwecke (ADR 0247). Der Betrag hat das
    Vorzeichen des Umsatzes; alle Teile ergeben zusammen genau seinen Betrag. ``Umsatz.kategorie``
    bleibt die Kategorie des größten Teils. Nur über ``apps/bank/aufteilen.py``."""

    umsatz = models.ForeignKey(Umsatz, on_delete=models.CASCADE, related_name="kategorieteile")
    kategorie = models.ForeignKey(Kategorie, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="teile", verbose_name="Kategorie")  # fmt: skip
    betrag = models.DecimalField("Betrag", max_digits=12, decimal_places=2)
    # Ein Teil kann statt einer Kategorie eine Spende sein (ADR 0247, Nachtrag): 100 € Spende und
    # 50 € Mitgliedsbeitrag in einer Überweisung. Die Spende hat genau den Betrag des Teils;
    # ``spende`` ist leer, solange der Spender noch nicht gewählt ist (oder die Spende gelöscht).
    ist_spende = models.BooleanField("ist eine Spende", default=False)
    spende = models.ForeignKey("spenden.Spende", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="umsatzteile", verbose_name="Spende")  # fmt: skip
    # beim Aufteilen angelegt (geht beim Aufheben in den Papierkorb) – nicht nur zugeordnet
    spende_angelegt = models.BooleanField("Spende beim Aufteilen angelegt", default=False)

    class Meta:
        verbose_name = "Teil eines Umsatzes nach Kategorie"
        verbose_name_plural = "Teile von Umsätzen nach Kategorie"
        ordering = ["umsatz", "pk"]

    def __str__(self):
        if self.ist_spende:
            return f"Spende {self.betrag}"
        return f"{self.kategorie or 'ohne Kategorie'} {self.betrag}"


auditlog.register(Kategorieteil)


class FinanzberichtEinstellungen(models.Model):
    """Wie der Finanzbericht für die Jahreshauptversammlung aussieht (ADR 0263, Singleton):
    welche Folien, eigene Texte, welche Kategorien nur unter „Sonstiges“ erscheinen, welche keine
    eigene Folie mit Unterkategorien bekommen und welche Konten nicht in den Kontoständen stehen."""

    EINZIGE_ID = 1
    FOLIEN = [
        ("ueberblick", "Überblick"),
        ("konten", "Kontostände"),
        ("einnahmen", "Einnahmen"),
        ("ausgaben", "Ausgaben"),
        ("einzeln", "Unterkategorien je Kategorie"),
        ("vergleich", "Vergleich mit dem Vorjahr"),
        ("budget", "Ausblick: Budget fürs nächste Jahr"),
        ("dank", "Dank"),
    ]
    RUNDEN = [(1, "auf volle Euro"), (10, "auf 10 €"), (50, "auf 50 €"), (100, "auf 100 €"),
              (500, "auf 500 €"), (1000, "auf 1.000 €")]  # fmt: skip

    folien_aus = models.JSONField(default=list, blank=True)
    untertitel = models.CharField("Untertitel", max_length=120, blank=True,
                                  default="Jahreshauptversammlung")  # fmt: skip
    anmerkung = models.TextField(
        "Anmerkung zum Überblick", blank=True,
        help_text="Steht auf der Folie „Überblick“ unter dem Ergebnis, z. B. eine kurze Erklärung.",
    )  # fmt: skip
    dank_titel = models.CharField("Letzte Folie: Überschrift", max_length=120,
                                  default="Vielen Dank!")  # fmt: skip
    dank_text = models.CharField("Letzte Folie: Text", max_length=200, blank=True,
                                 default="Fragen zum Finanzbericht?")  # fmt: skip
    zu_sonstiges = models.ManyToManyField(
        Kategorie, blank=True, related_name="+", verbose_name="Nur unter „Sonstiges“",
        help_text="Diese Kategorien erscheinen nicht einzeln, sondern zusammen als „Sonstiges“.",
    )  # fmt: skip
    ohne_folie = models.ManyToManyField(
        Kategorie, blank=True, related_name="+", verbose_name="Ohne Folie für Unterkategorien",
        help_text="Nur die Summe zeigen, z. B. bei Personalkosten mit wenigen Angestellten.",
    )  # fmt: skip
    ausgeblendet = models.ManyToManyField(
        Kategorie, blank=True, related_name="+", verbose_name="Kategorien nicht zeigen",
        help_text="Diese Kategorien (auch einzelne Unterkategorien) fehlen ganz im Bericht und "
        "zählen auch in den Summen nicht mit.",
    )  # fmt: skip
    konten_aus = models.ManyToManyField(
        Bankkonto, blank=True, related_name="+", verbose_name="Konten nicht zeigen",
        help_text="Diese Konten fehlen auf der Folie „Kontostände“. Ihre Umsätze zählen mit.",
    )  # fmt: skip
    # Ausblick: Budget fürs nächste Jahr (ADR 0263, Nachtrag)
    budget_aufschlag = models.DecimalField(
        "Aufschlag in %", max_digits=4, decimal_places=1, default=Decimal("3"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
        help_text="So viel kommt auf die Beträge dieses Jahres drauf, z. B. 2 oder 3.",
    )  # fmt: skip
    budget_runden = models.PositiveIntegerField(
        "Aufrunden", choices=RUNDEN, default=100,
        help_text="Jeder Planbetrag wird nach dem Aufschlag auf diesen Betrag aufgerundet.",
    )  # fmt: skip
    budget_nur_ausgaben = models.BooleanField(
        "Aufschlag nur auf Ausgaben", default=False,
        help_text="Die Einnahmen werden dann ohne Aufschlag geplant (nur aufgerundet).",
    )  # fmt: skip
    budget_von_hand = models.JSONField(default=dict, blank=True)  # „ein:Name“ → Betrag als Text

    class Meta:
        verbose_name = "Einstellungen für den Finanzbericht"
        verbose_name_plural = "Einstellungen für den Finanzbericht"

    def __str__(self):
        return "Einstellungen für den Finanzbericht"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls):
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    @property
    def folien(self) -> set[str]:
        """Die Kennungen der Folien, die gezeigt werden."""
        return {k for k, _ in self.FOLIEN} - set(self.folien_aus or [])


auditlog.register(
    FinanzberichtEinstellungen,
    m2m_fields={"zu_sonstiges", "ohne_folie", "ausgeblendet", "konten_aus"},
)


class DatevEinstellungen(models.Model):
    """Angaben für den DATEV-Export an das Steuerbüro (ADR 0242, Singleton). Berater- und
    Mandantennummer trägt die Tafel selbst ein; sie stehen nirgends im Programm."""

    EINZIGE_ID = 1

    class Kontenrahmen(models.TextChoices):
        SKR03 = "03", "SKR 03"
        SKR04 = "04", "SKR 04"
        SKR49 = "49", "SKR 49 (Vereine, bis 2024)"
        SKR42 = "42", "SKR 42 (Vereine, ab 2025)"

    kontenrahmen = models.CharField(
        "Kontenrahmen", max_length=2, choices=Kontenrahmen.choices, default=Kontenrahmen.SKR03,
        help_text="Den nennt das Steuerbüro.",
    )  # fmt: skip
    berater = models.PositiveIntegerField(
        "Beraternummer", null=True, blank=True,
        help_text="Vom Steuerbüro, 4 bis 7 Ziffern.",
    )  # fmt: skip
    mandant = models.PositiveIntegerField(
        "Mandantennummer", null=True, blank=True,
        help_text="Die Nummer des Vereins beim Steuerbüro, 1 bis 5 Ziffern.",
    )  # fmt: skip
    sachkontenlaenge = models.PositiveSmallIntegerField(
        "Länge der Sachkonten", default=4,
        help_text="Meist 4. Nur ändern, wenn das Steuerbüro es sagt (4 bis 8).",
    )  # fmt: skip
    wj_beginn = models.PositiveSmallIntegerField(
        "Geschäftsjahr beginnt im Monat", default=1,
        choices=[(m, n) for m, n in enumerate(
            ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
             "September", "Oktober", "November", "Dezember"], start=1)],
        help_text="Eine Exportdatei umfasst höchstens ein Geschäftsjahr.",
    )  # fmt: skip
    konto_spenden = models.CharField(
        "Gegenkonto für Geldspenden", max_length=8, blank=True,
        help_text="Für Umsätze, die als Spende übernommen sind (Sphäre: ideeller Bereich).",
    )  # fmt: skip
    konto_dauerspenden = models.CharField(
        "Gegenkonto für Dauerspenden", max_length=8, blank=True,
        help_text="Für Sammellastschriften der Spenden-Abos. Leer = wie Geldspenden.",
    )  # fmt: skip
    konto_beitraege = models.CharField(
        "Gegenkonto für Mitgliedsbeiträge", max_length=8, blank=True,
        help_text="Für Spenden, die als Mitgliedsbeitrag gekennzeichnet sind. Leer = wie Spenden.",
    )  # fmt: skip
    konto_geldtransit = models.CharField(
        "Geldtransit", max_length=8, blank=True,
        help_text="Für Umbuchungen zwischen eigenen Konten (z. B. Bargeld zur Bank).",
    )  # fmt: skip
    konto_ungeklaert = models.CharField(
        "Gegenkonto, wenn nichts passt", max_length=8, blank=True,
        help_text="Für Umsätze ohne Kategorie mit DATEV-Konto. Das Steuerbüro ordnet sie dann "
        "selbst zu. Leer = solche Umsätze verhindern den Export.",
    )  # fmt: skip
    konto_abrechnung_ein = models.CharField(
        "Einnahmen der Ausgabestellen", max_length=8, blank=True,
        help_text="Gegenkonto für die Bareinnahmen aus den Abrechnungen der Ausgabestellen.",
    )  # fmt: skip
    konto_abrechnung_aus = models.CharField(
        "Ausgaben der Ausgabestellen", max_length=8, blank=True,
        help_text="Gegenkonto für Ausgaben aus den Abrechnungen, wenn für die Art der Ausgabe "
        "kein eigenes eingetragen ist.",
    )  # fmt: skip
    sphaere_abrechnung = models.CharField(
        "Sphäre der Abrechnungen", max_length=12, blank=True, choices=SPHAEREN,
    )  # fmt: skip
    # Art einer Ausgabe der Ausgabestellen (Text aus den Abrechnungs-Einstellungen) → Gegenkonto
    art_konten = models.JSONField(default=dict, blank=True, editable=False)
    kost_ideell = models.CharField("Kostenstelle ideeller Bereich", max_length=36, blank=True)
    kost_vermoegen = models.CharField("Kostenstelle Vermögensverwaltung", max_length=36,
                                      blank=True)  # fmt: skip
    kost_zweck = models.CharField("Kostenstelle Zweckbetrieb", max_length=36, blank=True)
    kost_wirtschaft = models.CharField("Kostenstelle wirtschaftlicher Geschäftsbetrieb",
                                       max_length=36, blank=True)  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen für den DATEV-Export"
        verbose_name_plural = "Einstellungen für den DATEV-Export"

    def __str__(self):
        return "Einstellungen für den DATEV-Export"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls):
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    def kostenstelle(self, sphaere: str) -> str:
        return getattr(self, f"kost_{sphaere}", "") if sphaere else ""


auditlog.register(DatevEinstellungen)


class DatevKonto(models.Model):
    """Ein Sachkonto aus dem Kontenplan, mit dem das Steuerbüro für die Tafel bucht (ADR 0243).
    Die Tafel liest die Liste ein oder trägt sie von Hand ein; danach stehen die Konten überall zur
    Wahl, wo bintafeln ein DATEV-Konto braucht."""

    nummer = models.CharField("Kontonummer", max_length=8, unique=True)
    bezeichnung = models.CharField("Bezeichnung", max_length=120, blank=True)

    class Meta:
        verbose_name = "DATEV-Konto"
        verbose_name_plural = "DATEV-Konten"
        ordering = ["nummer"]

    def __str__(self):
        return f"{self.nummer} {self.bezeichnung}".strip()


auditlog.register(DatevKonto)
